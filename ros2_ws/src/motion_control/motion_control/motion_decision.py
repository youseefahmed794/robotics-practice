"""Beginner-level distance classification for a log-only exercise."""

import math


def decide_motion(distance):
    """Return the log label for a finite, non-negative distance in meters."""
    if isinstance(distance, bool) or not isinstance(distance, (int, float)):
        return "INVALID"

    try:
        distance = float(distance)
    except (ValueError, TypeError, OverflowError):
        return "INVALID"

    if not math.isfinite(distance) or distance < 0:
        return "INVALID"

    if distance < 0.5:
        return "STOP"
    if distance < 1.0:
        return "SLOW"
    return "GO"


def main():
    """Run one manual-input exercise without controlling any hardware."""
    try:
        distance = float(input("Enter distance in meters: "))
    except (ValueError, EOFError):
        print("Invalid distance -> INVALID")
        return
    print(distance, decide_motion(distance))


if __name__ == "__main__":
    main()
