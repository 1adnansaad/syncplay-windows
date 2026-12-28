"""Playback positions reported by individual users (the "userPositions" feature).

A sample is {"position": seconds, "paused": bool}. The server relays samples to
clients in the same room with an added "age" in seconds, so no peer ever has to
trust another machine's clock. Time is measured with time.monotonic().
"""
import math
import time

from syncplay import constants


def _isNumber(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def isValidPositionSample(sample):
    return (
        isinstance(sample, dict) and
        _isNumber(sample.get("position")) and
        0 <= sample["position"] <= constants.USER_POSITION_MAX and
        isinstance(sample.get("paused"), bool)
    )


class PositionSample(object):
    def __init__(self, position, paused, sampledAt):
        self.position = position
        self.paused = paused
        self.sampledAt = sampledAt

    def age(self, now):
        return max(0.0, now - self.sampledAt)

    def positionAt(self, now):
        return self.position if self.paused else self.position + self.age(now)


class UserPositions(object):
    """Client-side store of the latest sample for each other user in the room."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._samples = {}

    def update(self, samples, messageAge=0):
        """Replace all samples with those of the latest server message."""
        now = self._clock()
        self._samples = {}
        if not isinstance(samples, dict):
            return
        for username, sample in samples.items():
            if not isValidPositionSample(sample):
                continue
            age = sample.get("age", 0)
            if not _isNumber(age) or age < 0:
                continue
            self._samples[username] = PositionSample(
                sample["position"], sample["paused"], now - age - max(0, messageAge))

    def clear(self):
        self._samples = {}

    def forget(self, username):
        self._samples.pop(username, None)

    def getPosition(self, username):
        """Position of the user right now, or None if unavailable or stale."""
        now = self._clock()
        sample = self._samples.get(username)
        if sample is None or sample.age(now) > constants.USER_POSITION_EXPIRY:
            return None
        return sample.positionAt(now)
