import unittest

import tests.harness  # noqa: F401 - has to come before syncplay
from syncplay import constants, utils
from syncplay.ui.room import logic


class OffsetTest(unittest.TestCase):
    def test_text(self):
        for offset, text in (
                (None, "\u2013"), (0, "00:00"), (0.4, "00:00"), (-0.4, "00:00"), (-5, "-00:05"), (12, "+00:12"),
                (0.6, "+00:01"), (-59.7, "-01:00"), (3725, "+1:02:05"), (-360000, "-100:00:00")):
            self.assertEqual(text, logic.formatOffset(offset))

    def test_level(self):
        for offset, level in (
                (None, logic.UNKNOWN), (0, logic.IN_SYNC), (1, logic.IN_SYNC), (-1, logic.IN_SYNC), (1.01, logic.CLOSE),
                (-5, logic.CLOSE), (5, logic.CLOSE), (5.01, logic.APART), (-3600, logic.APART)):
            self.assertEqual(level, logic.offsetLevel(offset), offset)


class FileMatchTest(unittest.TestCase):
    mine = {"name": "Film (2001).mkv", "size": 1000, "duration": 60.0}

    def check(self, expected, details=(), **changes):
        self.assertEqual((expected, list(details)), logic.compareFiles(self.mine, dict(self.mine, **changes)))

    def test_known(self):
        self.check(logic.MATCH)
        self.check(logic.MATCH, name=utils.hashFilename(self.mine["name"]), size=utils.hashFilesize(1000))
        self.check(logic.MISMATCH, ["filename"], name="Other.mkv")
        self.check(logic.MISMATCH, ["filesize", "duration"], size=5, duration=90.0)

    def test_hidden_is_not_a_match(self):
        hidden = constants.PRIVACY_HIDDENFILENAME
        self.check(logic.UNKNOWN, name=hidden, size=0)
        self.check(logic.UNKNOWN, name=hidden, size=0, duration=0)
        self.check(logic.MATCH, name=hidden)
        self.check(logic.MISMATCH, ["duration"], name=hidden, size=0, duration=90.0)
        self.assertEqual(logic.UNKNOWN, logic.compareFiles(self.mine, None)[0])
        self.assertEqual(
            {logic.MATCH: 1, logic.MISMATCH: 1, logic.UNKNOWN: 1},
            logic.countMatches(self.mine, [dict(self.mine), dict(self.mine, name="x"), None]))


class ReadyButtonTest(unittest.TestCase):
    def test_states(self):
        self.assertEqual(logic.READY_RECONNECTING, logic.readyButtonState(False, True, True, True))
        self.assertEqual(logic.READY_UNSUPPORTED, logic.readyButtonState(True, False, True, True))
        self.assertEqual(logic.READY_SELECT_MEDIA, logic.readyButtonState(True, True, False, True))
        self.assertEqual(logic.READY_OFF, logic.readyButtonState(True, True, True, None))
        self.assertEqual(logic.READY_ON, logic.readyButtonState(True, True, True, True))


class ScrollTest(unittest.TestCase):
    def test_pauses_at_both_ends(self):
        for now, position, change in ((0, 0, 2), (1.5, 0, 0.5), (3, 30, 1 / 30), (4, 60, 2), (5.5, 60, 0.5), (6, 0, 2)):
            self.assertEqual((position, change), logic.scrollPosition(now, 60), now)


class OverlayTest(unittest.TestCase):
    def setUp(self):
        self.overlay = logic.OverlayVisibility(hold=3, fade=2)

    def test_holds_then_fades_to_exactly_nothing(self):
        self.overlay.reveal(10)
        for now, opacity in ((10, 1), (13, 1), (14, 0.5), (15, 0), (99, 0)):
            self.assertEqual(opacity, self.overlay.opacity(now), now)
        self.assertEqual(3, self.overlay.nextChange(10))
        self.assertIsNone(self.overlay.nextChange(15))

    def test_events_restart_the_timer(self):
        self.overlay.reveal(10)
        self.overlay.reveal(14)  # While fading
        self.assertEqual(1, self.overlay.opacity(17))
        self.assertEqual(0.5, self.overlay.opacity(18))

    def test_stays_while_needed(self):
        for reason in ("paused", "typing", "reconnecting"):
            self.overlay.stayWhile(reason, True, 0)
        self.assertEqual(1, self.overlay.opacity(1000))
        self.assertIsNone(self.overlay.nextChange(1000))
        self.overlay.stayWhile("paused", False, 1000)
        self.overlay.stayWhile("typing", False, 1001)
        self.assertEqual(1, self.overlay.opacity(2000))
        self.overlay.stayWhile("reconnecting", False, 2000)  # Confirmation, then gone
        self.assertEqual(1, self.overlay.opacity(2003))
        self.assertEqual(0, self.overlay.opacity(2005))

    def test_repeating_a_state_is_not_an_event(self):
        self.overlay.stayWhile("paused", True, 0)
        self.overlay.stayWhile("paused", False, 10)
        self.overlay.stayWhile("paused", False, 14)
        self.assertEqual(0, self.overlay.opacity(15))

    def test_disabled_beats_everything(self):
        self.overlay.setEnabled(False, 0)
        self.overlay.stayWhile("paused", True, 1)
        self.overlay.stayWhile("reconnecting", True, 1)
        self.overlay.reveal(2)
        self.assertEqual(0, self.overlay.opacity(2))
        self.overlay.setEnabled(True, 3)
        self.assertEqual(1, self.overlay.opacity(3))

    def test_no_fade(self):
        overlay = logic.OverlayVisibility(hold=0, fade=0)
        overlay.reveal(1)
        self.assertEqual(0, overlay.opacity(1.01))


class HotkeyTest(unittest.TestCase):
    def test_parsing(self):
        self.assertEqual((6, ord("O")), logic.parseHotkey("Ctrl+Shift+O"))
        self.assertEqual((6, 9), logic.parseHotkey("Ctrl+Shift+Tab"))
        self.assertEqual((1, 0x70), logic.parseHotkey("Alt+F1"))
        for text in (None, "", "A", "Shift+A", "Esc", "Ctrl+Esc", "Ctrl", "Ctrl+Ctrl+A", "Ctrl+\u00e9", "+", "Tab"):
            self.assertIsNone(logic.parseHotkey(text), text)
        for text in "Alt+Tab", "Shift+Alt+Tab", "Alt+Space", "Alt+F4", "Alt+Return":
            self.assertIsNone(logic.parseHotkey(text), text)  # Those of Windows
        for text in logic.DEFAULT_HOTKEYS.values():
            self.assertEqual(text, logic.hotkeyText(*logic.parseHotkey(text)))
        self.assertIsNone(logic.hotkeyText(0, ord("A")))
        self.assertIsNone(logic.hotkeyText(2, 0x1B))  # Escape

    def test_saved_changes(self):
        hotkeys = logic.effectiveHotkeys({"reconnect": "", "toggleReady": "Alt+R", "unknown": "Alt+X", "toggleOverlay": "O"})
        self.assertEqual("", hotkeys["reconnect"])
        self.assertEqual("Alt+R", hotkeys["toggleReady"])
        self.assertEqual("Alt+O", hotkeys["toggleOverlay"])
        self.assertNotIn("unknown", hotkeys)
        self.assertEqual(logic.DEFAULT_HOTKEYS, logic.effectiveHotkeys("garbage"))

    def test_duplicates(self):
        self.assertEqual(set(), logic.duplicateHotkeys(logic.DEFAULT_HOTKEYS))
        self.assertEqual({"a", "b"}, logic.duplicateHotkeys({"a": "Alt+X", "b": "Alt+X", "c": "", "d": ""}))


if __name__ == "__main__":
    unittest.main()
