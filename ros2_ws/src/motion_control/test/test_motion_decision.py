"""Offline decision, CLI, and mocked subscriber regression tests."""

import importlib
import math
from pathlib import Path
import subprocess
import sys
import types
import unittest
from unittest.mock import patch

from motion_control.motion_decision import decide_motion


ROOT = Path(__file__).resolve().parents[4]


class TestDecision(unittest.TestCase):
    """Verify the documented thresholds and malformed-input behavior."""

    def test_original_valid_thresholds(self):
        """Preserve the six historical finite-input decisions."""
        cases = [(0, "STOP"), (0.49, "STOP"), (0.5, "SLOW"),
                 (0.99, "SLOW"), (1.0, "GO"), (2.0, "GO")]
        for distance, expected in cases:
            with self.subTest(distance=distance):
                self.assertEqual(decide_motion(distance), expected)

    def test_exact_threshold_neighbors(self):
        """Check representable values immediately around both boundaries."""
        cases = [(math.nextafter(0.5, 0.0), "STOP"),
                 (math.nextafter(0.5, 1.0), "SLOW"),
                 (math.nextafter(1.0, 0.5), "SLOW"),
                 (math.nextafter(1.0, 2.0), "GO"),
                 (-0.0, "STOP")]
        for distance, expected in cases:
            with self.subTest(distance=distance):
                self.assertEqual(decide_motion(distance), expected)

    def test_nonfinite_distances(self):
        """NaN and infinities produce INVALID, never GO or STOP."""
        for value in [float("nan"), float("inf"), -float("inf")]:
            with self.subTest(value=value):
                self.assertEqual(decide_motion(value), "INVALID")

    def test_negative_distances(self):
        """Impossible negative distances are invalid inputs."""
        for value in [-0.01, -1, -100.0]:
            with self.subTest(value=value):
                self.assertEqual(decide_motion(value), "INVALID")

    def test_invalid_types_and_unrepresentable_values(self):
        """Reject unsupported types and values outside finite float range."""
        for value in [None, True, False, "1.0", [], 10**400]:
            with self.subTest(value=repr(value)[:80]):
                self.assertEqual(decide_motion(value), "INVALID")

    def test_standalone_import_uses_pure_logic(self):
        """Import the root wrapper without prompting and compare decisions."""
        with patch.object(sys, "path", [str(ROOT), *sys.path]):
            standalone = importlib.import_module("motion_decision")
        for value in [0.0, 0.5, 1.0, -0.01, float("nan"), float("inf")]:
            with self.subTest(value=value):
                self.assertEqual(standalone.decide_motion(value),
                                 decide_motion(value))

    def test_root_cli_valid(self):
        """Exercise the actual CLI entry point on a valid manual value."""
        result = subprocess.run(
            [sys.executable, str(ROOT / "motion_decision.py")],
            input="0.7\n", text=True, capture_output=True,
            cwd=ROOT, timeout=3, check=True,
        )
        self.assertIn("0.7 SLOW", result.stdout)

    def test_root_cli_invalid(self):
        """Malformed or non-finite input does not produce a motion label."""
        for value in ["nope\n", "nan\n", "inf\n", "-1\n", ""]:
            with self.subTest(value=value):
                result = subprocess.run(
                    [sys.executable, str(ROOT / "motion_decision.py")],
                    input=value, text=True, capture_output=True,
                    cwd=ROOT, timeout=3, check=True,
                )
                self.assertIn("INVALID", result.stdout)
                self.assertNotIn("Traceback", result.stderr)


class TestMockedSubscriber(unittest.TestCase):
    """Exercise the real callback with a minimal synthetic ROS facade."""

    def test_subscription_callback_and_cleanup(self):
        """Check labels, warnings, one subscription, and no publisher."""
        infos, warnings, subscriptions, cleanup = [], [], [], []

        class Float64:
            """Minimal message shape for offline callback verification."""
            def __init__(self, data):
                """Store the synthetic value."""
                self.data = data

        class FakeNode:
            """Log and subscribe only: no publisher API is exposed."""
            def get_logger(self):
                """Return captured log methods."""
                return types.SimpleNamespace(info=infos.append,
                                             warning=warnings.append)

            def create_subscription(self, msg_type, topic, callback, depth):
                """Record the subscriber contract."""
                subscriptions.append((msg_type, topic, callback, depth))

            def destroy_node(self):
                """Record node cleanup."""
                cleanup.append("destroy")

        class ExternalShutdownException(Exception):
            """Synthetic shutdown exception type."""

        fake_node = FakeNode()
        fixtures = [0.3, 0.7, 1.5, float("nan"), float("inf"),
                    -float("inf"), -0.1]

        def spin(node):
            """Drive the registered callback with synthetic messages."""
            self.assertIs(node, fake_node)
            callback = subscriptions[0][2]
            for value in fixtures:
                callback(Float64(value))

        rclpy = types.ModuleType("rclpy")
        rclpy.init = lambda: cleanup.append("init")
        rclpy.create_node = lambda name: fake_node
        rclpy.spin = spin
        rclpy.ok = lambda: True
        rclpy.shutdown = lambda: cleanup.append("shutdown")
        rclpy.executors = types.SimpleNamespace(
            ExternalShutdownException=ExternalShutdownException)
        std_msgs = types.ModuleType("std_msgs")
        messages = types.ModuleType("std_msgs.msg")
        messages.Float64 = Float64
        std_msgs.msg = messages
        with patch.dict(sys.modules, {"rclpy": rclpy, "std_msgs": std_msgs,
                                      "std_msgs.msg": messages}):
            # Force this test to exercise the installed module's own import.
            sys.modules.pop("motion_control.distance_listener", None)
            listener = importlib.import_module(
                "motion_control.distance_listener")
            listener.main()
            sys.modules.pop("motion_control.distance_listener", None)

        self.assertEqual(len(subscriptions), 1)
        self.assertEqual(subscriptions[0][0], Float64)
        self.assertEqual(subscriptions[0][1], "/distance")
        self.assertEqual(subscriptions[0][3], 10)
        self.assertEqual(infos, ["Node started", "Distance: 0.3 m -> STOP",
                                "Distance: 0.7 m -> SLOW",
                                "Distance: 1.5 m -> GO"])
        self.assertEqual(len(warnings), 4)
        self.assertTrue(all("-> INVALID" in line for line in warnings))
        self.assertEqual(cleanup, ["init", "destroy", "shutdown"])


if __name__ == "__main__":
    unittest.main()
