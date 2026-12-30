"""Run the standalone exercise using the same decision logic as ROS 2."""

from ros2_ws.src.motion_control.motion_control.motion_decision import (
    decide_motion,
    main,
)

__all__ = ["decide_motion", "main"]


if __name__ == "__main__":
    main()
