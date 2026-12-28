"""Rules behind the room window and overlay. No Qt, no Windows and no clock, so all of it can be tested."""
import colorsys
import zlib

from syncplay import constants, utils

IN_SYNC, CLOSE, APART, UNKNOWN = "inSync", "close", "apart", "unknown"


def offsetLevel(offset):
    if offset is None:
        return UNKNOWN
    offset = abs(offset)
    return IN_SYNC if offset <= 1 else CLOSE if offset <= 5 else APART


def formatDuration(seconds):
    minutes, seconds = divmod(int(seconds + 0.5), 60)
    hours, minutes = divmod(minutes, 60)
    return "{}:{:02}:{:02}".format(hours, minutes, seconds) if hours else "{:02}:{:02}".format(minutes, seconds)


def formatOffset(offset):
    """Positive if ahead. The sign is part of the text, so it does not depend on colour."""
    if offset is None:
        return "\u2013"
    text = formatDuration(abs(offset))
    if text == "00:00":
        return text
    return ("+" if offset > 0 else "-") + text


SCROLL_SPEED, SCROLL_PAUSE = 30.0, 2.0  # Pixels per second, and seconds at either end


def scrollPosition(now, distance):
    """For text which is too long by the distance: (pixels it is moved to the left, seconds until that changes)"""
    end = SCROLL_PAUSE + distance / SCROLL_SPEED
    now %= end + SCROLL_PAUSE
    if now < SCROLL_PAUSE:
        return 0, SCROLL_PAUSE - now
    if now < end:
        return int((now - SCROLL_PAUSE) * SCROLL_SPEED), 1 / SCROLL_SPEED
    return distance, end + SCROLL_PAUSE - now


# Comparing files. The functions in utils treat hidden details as equal, which is right for not
# raising false alarms, but must not be presented as a match.

MATCH, MISMATCH = "match", "mismatch"  # Or UNKNOWN


def compareFiles(file1, file2):
    """(MATCH/MISMATCH/UNKNOWN, names of the details which differ)"""
    if not file1 or not file2:
        return UNKNOWN, []
    names = file1.get("name"), file2.get("name")
    sizes = file1.get("size"), file2.get("size")
    durations = file1.get("duration"), file2.get("duration")
    sameName = sameSize = sameDuration = None
    if all(names) and constants.PRIVACY_HIDDENFILENAME not in names:
        sameName = bool(utils.sameFilename(*names))
    if all(sizes):
        sameSize = bool(utils.sameFilesize(*sizes))
    if all(isinstance(duration, (int, float)) and duration > 0 for duration in durations):
        sameDuration = abs(round(durations[0]) - round(durations[1])) < constants.DIFFERENT_DURATION_THRESHOLD
    different = [
        detail for detail, same in (("filename", sameName), ("filesize", sameSize), ("duration", sameDuration))
        if same is False]
    if different:
        return MISMATCH, different
    return (MATCH if sameName or sameSize else UNKNOWN), []


def countMatches(file_, others):
    counts = {MATCH: 0, MISMATCH: 0, UNKNOWN: 0}
    for other in others:
        counts[compareFiles(file_, other)[0]] += 1
    return counts


# The ready button

READY_UNSUPPORTED, READY_RECONNECTING, READY_SELECT_MEDIA, READY_OFF, READY_ON = \
    "unsupported", "reconnecting", "selectMedia", "ready", "cancelReady"


def readyButtonState(connected, supported, hasFile, isReady):
    if not connected:
        return READY_RECONNECTING
    if not supported:
        return READY_UNSUPPORTED
    if not hasFile:
        return READY_SELECT_MEDIA
    return READY_ON if isReady else READY_OFF


class OverlayVisibility(object):
    """How visible the overlay is: held after an event, then faded until entirely gone.

    Being paused, typing, needing to reconnect, an open menu and the list of shortcuts each keep it visible. Being disabled beats everything.
    """
    def __init__(self, enabled=True, hold=constants.OVERLAY_HOLD_TIME, fade=constants.OVERLAY_FADE_TIME):
        self.enabled = enabled
        self.hold = hold
        self.fade = fade
        self._reasonsToStay = set()
        self._lastEvent = None

    def reveal(self, now):
        self._lastEvent = now

    def setEnabled(self, enabled, now):
        self.enabled = enabled
        self._lastEvent = now if enabled else None

    def stayWhile(self, reason, active, now):
        if active == (reason in self._reasonsToStay):
            return
        if active:
            self._reasonsToStay.add(reason)
        else:
            self._reasonsToStay.discard(reason)
        self.reveal(now)

    def isStayingWhile(self, reason):
        return reason in self._reasonsToStay

    def opacity(self, now):
        if not self.enabled:
            return 0.0
        if self._reasonsToStay:
            return 1.0
        if self._lastEvent is None:
            return 0.0
        fadingFor = now - self._lastEvent - self.hold
        if fadingFor <= 0:
            return 1.0
        if fadingFor >= self.fade:
            return 0.0
        return 1.0 - fadingFor / self.fade

    def nextChange(self, now):
        """Seconds until the opacity has to be looked at again. None if only an event can change it."""
        opacity = self.opacity(now)
        if opacity == 0.0 or self._reasonsToStay:
            return None
        if opacity == 1.0:
            return max(0.0, self._lastEvent + self.hold - now)
        return 0.03


# Hotkeys are written like "Ctrl+Shift+O"

MODIFIERS = {"Alt": 0x1, "Ctrl": 0x2, "Shift": 0x4, "Meta": 0x8}  # Values of RegisterHotKey
KEYS = {
    "Tab": 0x09, "Space": 0x20, "PgUp": 0x21, "PgDown": 0x22, "End": 0x23, "Home": 0x24, "Left": 0x25, "Up": 0x26,
    "Right": 0x27, "Down": 0x28, "Ins": 0x2D, "Del": 0x2E, "Backspace": 0x08, "Return": 0x0D}
KEYS.update({chr(code): code for code in list(range(0x30, 0x3A)) + list(range(0x41, 0x5B))})
KEYS.update({"F{}".format(number): 0x6F + number for number in range(1, 25)})

DEFAULT_HOTKEYS = {
    "toggleOverlay": "Alt+O",
    "revealOverlay": "Alt+T",
    "overlayChat": "Alt+C",
    "reconnect": "Alt+R",
    "toggleReady": "Alt+Y",
    "toggleWindow": "Alt+S",
    "toggleShortcuts": "Alt+K",
}

# Used by Windows itself, which does not always stop programs from taking them
RESERVED_HOTKEYS = {(modifiers, KEYS[key]) for modifiers, key in (
    (0x1, "Tab"), (0x5, "Tab"), (0x3, "Tab"), (0x7, "Tab"), (0x1, "Space"), (0x1, "Return"), (0x1, "F4"), (0x3, "Del"))}


def parseHotkey(text):
    """(modifiers, virtual key), or None if it is not usable as a hotkey.

    Ctrl, Alt or the Windows key is required, so that ordinary typing can never be captured.
    """
    parts = (text or "").split("+")
    if len(set(parts)) != len(parts) or parts[-1] not in KEYS or any(part not in MODIFIERS for part in parts[:-1]):
        return None
    modifiers = sum(MODIFIERS[part] for part in parts[:-1])
    if not modifiers & ~MODIFIERS["Shift"]:
        return None
    hotkey = modifiers, KEYS[parts[-1]]
    return None if hotkey in RESERVED_HOTKEYS else hotkey


def hotkeyText(modifiers, key):
    """The opposite of parseHotkey. None if it is not usable."""
    names = [name for name, code in KEYS.items() if code == key]
    if not names:
        return None
    text = "+".join([name for name in ("Ctrl", "Shift", "Alt", "Meta") if modifiers & MODIFIERS[name]] + names[:1])
    return text if parseHotkey(text) else None


def effectiveHotkeys(saved):
    """Defaults plus the changes made by the user. An empty text means disabled."""
    hotkeys = dict(DEFAULT_HOTKEYS)
    if isinstance(saved, dict):
        hotkeys.update({
            action: text for action, text in saved.items()
            if action in hotkeys and isinstance(text, str) and (text == "" or parseHotkey(text))})
    return hotkeys


def duplicateHotkeys(hotkeys):
    """Actions whose hotkey is also used by another action."""
    used = {}
    for action, text in hotkeys.items():
        if text:
            used.setdefault(parseHotkey(text) or text, []).append(action)
    return {action for actions in used.values() if len(actions) > 1 for action in actions}


def usernameColour(username, dark):
    """Always the same colour for the same name, readable on the given kind of background."""
    hue = (zlib.crc32(username.encode("utf-8")) % 360) / 360.0
    red, green, blue = colorsys.hls_to_rgb(hue, 0.75 if dark else 0.30, 0.65)
    return "#{:02x}{:02x}{:02x}".format(int(red * 255), int(green * 255), int(blue * 255))
