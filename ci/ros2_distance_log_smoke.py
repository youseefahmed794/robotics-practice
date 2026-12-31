#!/usr/bin/env python3
"""Real ROS 2 transport smoke for the existing log-only distance listener.

Run only in the isolated disposable CI container, with a freshly sourced
install. Publishes synthetic Float64 fixtures to /distance and nothing else.
No motor commands, action clients, physical sensors or hardware.
"""

import math
import os
import queue
import signal
import subprocess
import threading
import time

import rclpy
from std_msgs.msg import Float64


def wait_for(node, process, predicate, label, seconds=12):
    """Use a bounded wait; detect an unexpectedly exited listener."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if process.poll() is not None:
            raise RuntimeError(f"Listener exited before {label}: {process.returncode}")
        if predicate():
            return
        rclpy.spin_once(node, timeout_sec=0.1)
    raise TimeoutError(f"Timed out waiting for {label}")


def main():
    """Build no control graph: launch installed entry point and observe logs."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("Run this smoke only in the disposable GitHub CI job")
    if os.environ.get("ROS_AUTOMATIC_DISCOVERY_RANGE") != "LOCALHOST":
        raise RuntimeError("Refusing non-local ROS discovery")
    if os.environ.get("ROS_DOMAIN_ID") != "193":
        raise RuntimeError("Use the disposable CI domain 193")
    if os.environ.get("ROS_STATIC_PEERS"):
        raise RuntimeError("Refusing configured external ROS peers")

    env = dict(os.environ, RCUTILS_COLORIZED_OUTPUT="0",
               RCUTILS_LOGGING_BUFFERED_STREAM="0",
               RCUTILS_CONSOLE_OUTPUT_FORMAT="[{severity}] [{name}]: {message}")
    records = queue.Queue()
    lines = []
    process = None
    node = None
    reader = None
    success = False
    rclpy.init()
    try:
        node = rclpy.create_node("distance_smoke_fixture")
        publisher = node.create_publisher(Float64, "/distance", 10)
        process = subprocess.Popen(
            ["ros2", "run", "motion_control", "distance_listener"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            bufsize=1, start_new_session=True, env=env,
        )

        def capture():
            for line in process.stdout:
                line = line.rstrip()
                lines.append(line)
                records.put(line)
                print("LISTENER:", line, flush=True)

        reader = threading.Thread(target=capture, daemon=True)
        reader.start()

        def graph_ready():
            return (("distance_listener", "/") in node.get_node_names_and_namespaces()
                    and publisher.get_subscription_count() == 1)

        wait_for(node, process, graph_ready, "exactly one local subscription")
        publisher_names = dict(node.get_publisher_names_and_types_by_node(
            "distance_listener", "/"))
        assert set(publisher_names) <= {"/rosout", "/parameter_events"}, publisher_names
        subscriber_names = dict(node.get_subscriber_names_and_types_by_node(
            "distance_listener", "/"))
        assert subscriber_names.get("/distance") == ["std_msgs/msg/Float64"], subscriber_names
        print("GRAPH: typed /distance subscriber; only ROS infrastructure publishers",
              flush=True)

        # Preserve existing thresholds. Invalid readings are warnings only.
        fixtures = [(0.3, "STOP", "INFO"), (0.5, "SLOW", "INFO"),
                    (1.0, "GO", "INFO"), (-0.1, "INVALID", "WARN"),
                    (math.nan, "INVALID", "WARN"), (math.inf, "INVALID", "WARN"),
                    (-math.inf, "INVALID", "WARN")]
        for value, label, severity in fixtures:
            expected = f"[{severity}] [distance_listener]: Distance: {value} m -> {label}"
            message = Float64()
            message.data = value
            publisher.publish(message)

            def log_seen():
                while True:
                    try:
                        line = records.get_nowait()
                    except queue.Empty:
                        return False
                    if expected in line:
                        return True

            wait_for(node, process, log_seen, f"{severity} {value!r} -> {label}")
            print(f"PASS transport {severity}: {value!r} -> {label}", flush=True)

        success = True
    finally:
        if process is not None:
            # Signal the owned process group only; never kill other ROS nodes.
            # SIGINT exercises the installed subscriber's normal cleanup path.
            try:
                os.killpg(process.pid, signal.SIGINT)
            except ProcessLookupError:
                pass
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=5)
                success = False
                print("FAIL: bounded SIGINT shutdown timed out", flush=True)

            # Fail if a child survived the runner's exit. Reap any own child
            # group rather than affecting unrelated processes.
            try:
                os.killpg(process.pid, 0)
            except ProcessLookupError:
                pass
            else:
                os.killpg(process.pid, signal.SIGKILL)
                success = False
                print("FAIL: owned listener process group survived shutdown", flush=True)

            if reader is not None:
                reader.join(timeout=2)
                if reader.is_alive():
                    success = False
                    print("FAIL: listener output stream did not close", flush=True)
            if process.returncode not in (0, -signal.SIGINT, 130):
                success = False
                print(f"FAIL: listener exit code {process.returncode}", flush=True)
            if any("Traceback (most recent call last)" in line for line in lines):
                success = False
                print("FAIL: listener emitted a traceback", flush=True)
            if node is not None:
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    names = node.get_node_names_and_namespaces()
                    if ("distance_listener", "/") not in names:
                        print("PASS: listener absent from local graph after SIGINT", flush=True)
                        break
                    rclpy.spin_once(node, timeout_sec=0.1)
                else:
                    success = False
                    print("FAIL: listener did not leave local graph", flush=True)

        if node is not None:
            node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()

    if not success:
        raise RuntimeError("Transport or clean shutdown check failed")
    print("ROS2_LOG_ONLY_SMOKE_PASSED: 7/7 fixtures and bounded cleanup", flush=True)


if __name__ == "__main__":
    main()
