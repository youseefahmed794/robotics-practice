import math


def decide_motion(distance):
    """Return a conservative decision for a distance in meters."""
    if not math.isfinite(distance) or distance < 0.5:
        return "STOP"
    if distance < 1.0:
        return "SLOW"
    return "GO"


if __name__ == "__main__":
    distance = float(input("Enter distance in meters: "))
    print(distance, decide_motion(distance))
