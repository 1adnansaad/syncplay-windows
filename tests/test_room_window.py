"""The real room window with real clients and a real server, but nothing on the screen."""
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"
if sys.platform != "win32":
    raise unittest.SkipTest("The room window is only for Windows")

from tests.harness import Client, Server, advance, mediaFile, reset
from syncplay import constants
from syncplay.vendor.Qt import IsPySide6, QtCore, QtGui, QtWidgets
from syncplay.vendor.Qt.QtCore import Qt

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

from syncplay import ui
from syncplay.messages import getMessage
from syncplay.ui.ConfigurationGetter import ConfigurationGetter
from syncplay.ui.room import explorer, logic, window
from syncplay.ui.room.settings import RoomSettings


LONG = " ".join(str(number) for number in range(1000, 1040)) + ".mkv"  # Looks different wherever it is


class WindowTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(reset)
        self.folder = os.path.realpath(folder.name)

        def settings(_, name):
            return QtCore.QSettings(os.path.join(self.folder, name + ".test"), QtCore.QSettings.IniFormat)
        for module in ("syncplay.ui.gui", "syncplay.ui.room.window", "syncplay.ui.room.explorer"):
            self.patch(module + ".QSettings", settings)
        self.patch(
            "syncplay.ui.ConfigurationGetter.ConfigurationGetter._getConfigurationFilePath",
            lambda getter: os.path.join(self.folder, "syncplay.test"))
        open(os.path.join(self.folder, "syncplay.test"), "w").close()
        self.server = Server()

    def patch(self, target, replacement):
        patcher = mock.patch(target, replacement)
        patcher.start()
        self.addCleanup(patcher.stop)

    def join(self, name, **options):
        self.window = ui.GraphicalUI()
        client = Client(name, self.server, ui=self.window, checkForUpdatesAutomatically=False, **options)
        self.addCleanup(self.dispose, self.window)
        self.settle(3)
        self.assertTrue(self.window.isHidden())  # Until there is a player
        self.window._stopWaiting()
        return client, self.window

    @staticmethod
    def dispose(w):
        w.close()
        w.deleteLater()
        app.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)

    def settle(self, seconds=1.0):
        advance(seconds)
        self.window.session._tick()
        app.processEvents()

    def waitFor(self, condition):
        until = time.perf_counter() + 5
        while not condition():
            self.assertLess(time.perf_counter(), until, "Timed out")
            app.processEvents()

    def browse(self, *arguments):
        view = self.window.explorer
        view.goTo(*arguments)
        self.waitFor(lambda: view.status.text() != getMessage("room-loading"))
        return [entry.name for entry in view.model.entries]

    def test_is_used_and_complete(self):
        self.assertIsNone(ui.guiImportError)
        self.assertIs(window.RoomWindow, ui.GraphicalUI)
        client, w = self.join("a")
        self.assertTrue(client.client.hasRoomUI)
        self.assertIn(getMessage("room-connected"), w.connectionLabel.text())
        self.assertEqual("room", w.roomTitle.text())
        self.assertEqual(getMessage("room-ready-select-media"), w.lobby.readyButton.text())
        # Whatever MainWindow offers in its menus can still be reached
        self.assertEqual(5, len([action for action in w.moreMenu.actions() if action.menu()]))
        for widget in w.findChildren(QtWidgets.QToolButton):
            if widget.objectName() == "glyph":
                self.assertTrue(widget.accessibleName())

    def test_explorer(self):
        client, w = self.join("a")
        other = Client("b", self.server)
        advance(3)
        for name in ("Episode 10.mkv", "Episode 2.mkv", "notes.txt", "song.flac"):
            with open(os.path.join(self.folder, name), "wb") as f:
                f.write(b"x" * 100)
        os.makedirs(os.path.join(self.folder, "Season 2", "deep"))
        with open(os.path.join(self.folder, "Season 2", "deep", "Episode 99.mkv"), "wb"):
            pass
        view = w.explorer
        self.assertEqual(["Season 2", "Episode 2.mkv", "Episode 10.mkv", "song.flac"], self.browse(self.folder))
        view.searchEdit.setText("EPISODE")
        self.assertEqual(["Episode 2.mkv", "Episode 10.mkv"], [entry.name for entry in view.model.entries])
        view._searchSubfolders()
        self.waitFor(lambda: view.model.rowCount() == 3)
        view.searchEdit.clear()
        self.waitFor(lambda: view.model.rowCount() == 4)
        view._activate(view.model.index(0, 0))
        self.waitFor(lambda: [entry.name for entry in view.model.entries] == ["deep"])
        view.goUp()
        self.waitFor(lambda: view.model.rowCount() == 4)
        self.assertEqual("Season 2", view._selectedEntry().name)
        # Not media
        view.filterBox.setCurrentIndex(view.filterBox.findData("all"))
        view._activate(view.model.index(view.model.rowOf(os.path.join(self.folder, "notes.txt")), 0))
        self.assertIn("notes.txt", view.status.text())
        self.assertIsNone(client.user.file)
        # Loading is only for this user, and does not touch the playlist
        view._activate(view.model.index(view.model.rowOf(os.path.join(self.folder, "Episode 2.mkv")), 0))
        self.settle(4)
        self.assertEqual("Episode 2.mkv", client.user.file["name"])
        self.assertTrue(client.player.paused)
        self.assertEqual([], client.roomChanges())
        self.assertEqual([], other.ui.errors)
        self.assertIsNone(other.user.file)
        self.assertEqual([self.folder], view.recent)
        # Only this is
        view.playlistRequested.emit([os.path.join(self.folder, "Episode 10.mkv")])
        self.settle(2)
        self.assertEqual(["Episode 10.mkv"], other.client.playlist._playlist)
        self.assertNotIn(self.folder.lower(), str(client.sent).lower().replace("\\\\", "\\"))

    def test_places_which_cannot_be_opened(self):
        self.join("a")
        missing = os.path.join(self.folder, "missing")
        self.assertEqual([], self.browse(missing))
        self.assertEqual(getMessage("room-folder-missing").format(missing), self.window.explorer.status.text())
        self.patch("syncplay.ui.room.files.readFolder", mock.Mock(side_effect=PermissionError))
        self.browse(self.folder)
        self.assertEqual(getMessage("room-folder-denied").format(self.folder), self.window.explorer.status.text())
        self.assertIn("C:\\", self.browse(explorer.THIS_PC))

    def test_chat_is_plain_shared_and_separate_for_each_room(self):
        client, w = self.join("a")
        other = Client("b", self.server)
        advance(3)
        w.tabs.setCurrentIndex(1)
        other.client.sendChat("<b>bold</b> & <img src=x>")
        self.settle()
        self.assertIn("b  <b>bold</b> & <img src=x>", w.chat.view.toPlainText())
        self.assertEqual(1, w.chat.view.toPlainText().count("bold"))
        self.assertEqual(1, w.chat.unread)
        self.assertIn("(1)", w.tabs.tabText(0))
        self.assertNotIn("bold", w.outputbox.toPlainText())
        self.assertNotIn(getMessage("connected-successful-notification"), w.chat.view.toPlainText())  # For the log
        w.chatInput.setText("hello")
        w.sendChatMessage()
        self.settle()
        self.assertEqual([("a", "hello")], other.ui.chat[-1:])
        w.joinRoom("elsewhere")
        self.settle(2)
        self.assertNotIn("bold", w.chat.view.toPlainText())
        self.assertEqual(0, w.chat.unread)
        w.joinRoom("room")
        self.settle(2)
        self.assertEqual(1, w.chat.view.toPlainText().count("bold"))

    def test_outage(self):
        client, w = self.join("a", file=mediaFile("one.mkv"))
        client.client.changeReadyState(True)
        self.settle()
        self.assertEqual(getMessage("room-ready-cancel"), w.lobby.readyButton.text())
        w.session.addChatMessage("b", "before")
        w.chatInput.setText("draft")
        self.server.stop()
        self.settle(3)
        self.assertEqual(getMessage("room-reconnecting"), w.lobby.readyButton.text())
        self.assertFalse(w.lobby.readyButton.isEnabled())
        self.assertFalse(w.reconnectButton.isHidden())
        self.assertTrue(w.overlay.visibility.isStayingWhile("reconnecting"))
        w.sendChatMessage()
        self.assertEqual("draft", w.chatInput.text())
        self.server.start()
        for _ in range(5):
            w.reconnectButton.click()
        self.settle(5)
        self.assertTrue(w.session.isConnected())
        self.assertTrue(w.reconnectButton.isHidden())
        self.assertFalse(w.overlay.visibility.isStayingWhile("reconnecting"))
        texts = [entry.text for entry in w.session.history()]
        for text in ("before", getMessage("room-connection-lost-notice"), getMessage("room-reconnected-notice")):
            self.assertEqual(1, texts.count(text), text)
        self.assertIsNone(QtWidgets.QApplication.activeModalWidget())

    def test_room_with_operators(self):
        operator = Client("operator", self.server)
        advance(3)
        operator.client.createControlledRoom("cinema")
        advance(3)
        client, w = self.join("a", file=mediaFile("one.mkv"), room=operator.client.getRoom())
        self.assertTrue(operator.user.isController())
        self.assertFalse(w.session.canControl())
        self.assertFalse(w.playback.play.isEnabled())
        self.assertFalse(w.playback.slider.isEnabled())
        self.assertEqual(
            [("a", False), ("operator", True)], [(person.name, person.isOperator) for person in w.session.participants()])
        w.joinRoom("room")
        self.settle(2)
        self.assertTrue(w.playback.play.isEnabled())

    def test_overlay_follows_the_player(self):
        client, w = self.join("a", file=mediaFile("one.mkv"))
        self.assertTrue(w.config["overlayEnabled"])
        w._waitingForPlayer = True
        w.hide()
        places, state = {}, {"fullscreen": False}
        overlay = w.overlay
        for name, replacement in (
                ("isShown", lambda hwnd: True), ("monitorRect", lambda hwnd: (0, 0, 1920, 1080)),
                ("isFullscreen", lambda hwnd: state["fullscreen"]), ("findPlayerWindow", lambda processes: 1),
                ("placeAbove", lambda hwnd, target, *place: places.__setitem__(hwnd, place[:4]))):
            self.patch("syncplay.ui.room.winapi." + name, replacement)
        overlay._findPlayer(force=True)
        self.assertFalse(w.isHidden())
        overlay.playerWindow = 1
        w.session.history().clear()
        with mock.patch.object(overlay, "_findPlayer"):
            self.settle()
            self.assertTrue(client.player.paused)
            self.assertTrue(overlay.status.isVisible())
            self.assertFalse(overlay.chat.isVisible() or overlay.entry.isVisible())
            left, top, width, height = places[overlay._handles[0]]
            self.assertEqual((1920 - 20, 20), (left + width, top))
            self.assertIn("room", overlay.title.text())
            self.assertIn(getMessage("room-connected"), overlay.title.text())
            self.assertTrue(overlay.people.isHidden())  # Nobody else
            Client("other", self.server, file=mediaFile("one.mkv"))
            self.settle(2)
            self.assertFalse(overlay.people.isHidden())
            self.assertEqual(1, overlay.people.text().count("<tr>"))
            self.assertIn("other", overlay.people.text())
            # The hint, and the list of shortcuts it leads to
            self.assertEqual((20, 20), places[overlay._handles[4]][:2])
            hintSize = places[overlay._handles[4]][2:]
            self.assertIn("Alt+K", overlay.shortcutList.text())
            self.assertNotIn("Alt+O", overlay.shortcutList.text())
            w._hotkeyPressed("toggleShortcuts")
            self.assertIn("Alt+O", overlay.shortcutList.text())
            self.assertGreater(places[overlay._handles[4]][3], hintSize[1] * 3)
            w._hotkeyPressed("toggleShortcuts")
            self.assertEqual(hintSize, places[overlay._handles[4]][2:])
            w._hotkeyPressed("toggleShortcuts")
            w._applySettings({"hotkeys": {"toggleShortcuts": "", "reconnect": "Alt+J"}})
            self.assertFalse(overlay.shortcuts.isVisible() or overlay._listsShortcuts)
            w._applySettings({"hotkeys": {}})
            self.assertTrue(overlay.shortcuts.isVisible())
            with mock.patch.object(w.session, "isPaused", lambda: False):  # An open list does not keep the overlay up
                self.settle()
                w._hotkeyPressed("toggleShortcuts")
                for seconds, isVisible in ((8, True), (4, False)):
                    advance(seconds)
                    overlay._tick()
                    self.assertEqual(isVisible, overlay.shortcuts.isVisible() and "Alt+O" in overlay.shortcutList.text())
                overlay.reveal()
                self.assertTrue(overlay.shortcuts.isVisible())
                self.assertNotIn("Alt+O", overlay.shortcutList.text())
            w._hotkeyPressed("toggleReady")
            self.assertIn(getMessage("room-user-ready"), overlay.message.text())
            w.session.history().clear()
            # The chat box is there without any messages, but does not take the focus
            state["fullscreen"] = True
            self.settle()
            self.assertTrue(overlay.chat.isVisible() and overlay.entry.isVisible())
            self.assertIn(getMessage("room-chat-empty"), overlay.lines.text())
            self.assertEqual(getMessage("room-chat-placeholder"), overlay.input.placeholderText())
            self.assertFalse(overlay.visibility.isStayingWhile("typing"))
            left, top, width, height = places[overlay._handles[3]]
            self.assertEqual((20, 1080 - 80), (left, top + height))
            # Using it
            overlay._startTyping()
            self.assertEqual(getMessage("room-overlay-chat-placeholder"), overlay.input.placeholderText())
            overlay.closeChat()
            self.assertTrue(overlay.entry.isVisible())
            state["fullscreen"] = False
            self.settle()
            self.assertFalse(overlay.entry.isVisible())

    def test_closed_player(self):
        client, w = self.join("a", file=mediaFile("one.mkv"))
        self.assertTrue(w.playback.launch.isHidden())
        w.hide()
        client.client.playerStopped(client.player)
        self.assertFalse(w.isHidden())
        self.assertTrue(w.playback.controls.isHidden())
        self.assertTrue(w.playback.launch.isEnabled() and not w.playback.launch.isHidden())
        with mock.patch.dict(w.config, playerPath="C:\\VideoLAN\\vlc.exe"):
            w.playback.refresh()
            self.assertEqual(getMessage("room-launch-player").format("VLC"), w.playback.launch.text())
        self.settle(2)
        w.playback.launch.click()
        self.assertFalse(w.playback.launch.isEnabled())
        self.settle(3)
        self.assertTrue(w.playback.launch.isHidden() and not w.playback.controls.isHidden())
        self.assertEqual("one.mkv", client.user.file["name"])

    def test_syncing_from_the_menus(self):
        client, w = self.join("a", file=mediaFile("one.mkv"))
        other = Client("b", self.server)
        Client("c & d", self.server)
        self.settle(3)
        other.client.loadLocalFile(mediaFile("one.mkv"))
        self.settle(3)
        chosen = []
        client.client.syncToUser = lambda *args: chosen.append(args)

        def actions(name):
            menu = QtWidgets.QMenu()
            w.addPersonActions(menu, name)
            return menu, menu.actions()
        menu, own = actions("a")
        self.assertEqual([], own)
        menu, known = actions("b")
        self.assertEqual([True, True], [action.isEnabled() for action in known])
        for action in known:
            action.trigger()
        self.assertEqual([("b", False), ("b", True)], chosen)
        menu, unknown = actions("c & d")
        self.assertEqual([False] * 3, [action.isEnabled() for action in unknown])
        # On top of the player, found by where the click was
        overlay = w.overlay
        overlay._updateStatus(0)
        width, height = overlay.status.sizeFor(300)
        overlay.status.resize(width, height)
        overlay.status.column.activate()
        self.patch("syncplay.ui.room.winapi.activate", lambda hwnd: True)
        self.patch("syncplay.ui.room.winapi.windowProcess", lambda hwnd: os.getpid())
        for row, name in enumerate(("b", "c && d")):
            overlay._openPersonMenu(QtCore.QPoint(5, int(overlay.people.height() * (row + 0.5) / 2)))
            self.assertEqual(getMessage("room-sync-to").format(name), overlay._menu.actions()[0].text())
            self.assertTrue(overlay.visibility.isStayingWhile("menu"))
            overlay._menu.close()
            self.assertFalse(overlay.visibility.isStayingWhile("menu"))

    def test_long_file_names_scroll(self):
        for name, animations, scrolls in (("one.mkv", True, False), (LONG, True, True), (LONG, False, False)):
            with mock.patch("syncplay.ui.room.winapi.showsAnimations", lambda: animations):
                client, w = self.join("a", file=mediaFile(name))
                timer = w.lobby.people.itemDelegate()._scrollTimer
                timer.stop()
                with mock.patch("syncplay.ui.room.lobby.time.monotonic", lambda: 0):
                    start = w.lobby.people.grab().toImage()
                self.assertEqual(scrolls, timer.isActive())
                if IsPySide6:  # Qt 5 has no fonts without a screen
                    with mock.patch("syncplay.ui.room.lobby.time.monotonic", lambda: 4):
                        self.assertEqual(scrolls, w.lobby.people.grab().toImage() != start)
                w.close()

    def test_messages_from_other_threads(self):
        client, w = self.join("a")
        thread = threading.Thread(target=lambda: w.showErrorMessage("from a <a href='x'>thread</a>"))
        thread.start()
        thread.join()
        self.assertTrue(w.banner.isHidden())
        app.processEvents()
        self.assertEqual("from a thread", w.bannerText.text())

    def test_settings(self):
        client, w = self.join("a")
        dialog = RoomSettings(w, w.config, lambda text: text == "Ctrl+Alt+T")
        edit = dialog.hotkeys["reconnect"]

        def press(key, modifiers, code):
            edit.event(QtGui.QKeyEvent(QtCore.QEvent.KeyPress, key, modifiers, 0, code, 0))
        press(Qt.Key_T, Qt.ControlModifier | Qt.AltModifier, ord("T"))
        self.assertEqual("Ctrl+Alt+T", edit.text())
        self.assertEqual(getMessage("room-hotkey-conflict"), dialog._problems["reconnect"].text())
        press(Qt.Key_T, Qt.NoModifier, ord("T"))
        self.assertEqual("Ctrl+Alt+T", edit.text())
        press(Qt.Key_O, Qt.AltModifier, ord("O"))
        self.assertEqual(getMessage("room-hotkey-duplicate"), dialog._problems["toggleOverlay"].text())
        self.assertFalse(dialog._okButton.isEnabled())
        press(Qt.Key_Delete, Qt.NoModifier, 0x2E)
        self.assertTrue(dialog._okButton.isEnabled())
        dialog.times["overlayFadeSeconds"].setValue(0.5)
        dialog.checkboxes["pauseOnDisconnect"].setChecked(True)
        changes = dialog.changes(w.config)
        self.assertEqual({"overlayFadeSeconds": 0.5, "pauseOnDisconnect": True, "hotkeys": {"reconnect": ""}}, changes)
        w._applySettings(changes)
        w._hotkeyPressed("toggleOverlay")
        self.assertEqual(0.5, w.overlay.visibility.fade)
        self.assertFalse(w.overlay.visibility.enabled)
        saved = ConfigurationGetter()
        saved._parseConfigFile(saved._getConfigurationFilePath())
        self.assertEqual("False", str(saved._config["overlayEnabled"]))
        self.assertIn("reconnect", str(saved._config["hotkeys"]))

    def test_layout_is_remembered_and_everything_stops(self):
        client, w = self.join("a")
        w.resize(500, 600)
        app.processEvents()
        self.assertTrue(w.mediaPanel.isHidden())
        w.panelButtons[0].click()
        self.assertFalse(w.mediaPanel.isHidden())
        self.assertTrue(w.lobbySplitter.isHidden())
        self.browse(self.folder)
        w.toggleWindow()
        self.assertTrue(w.isHidden() or w.isMinimized())
        w.toggleWindow()
        self.assertFalse(w.isHidden())
        w.close()
        self.assertFalse(client.client._running)
        self.assertFalse(w.session._timer.isActive())
        self.assertEqual({}, w.hotkeys._registered)
        self.assertEqual([], w.overlay._hooks)
        client, w = self.join("a")
        self.assertEqual(self.folder, w.explorer.path)
        self.assertFalse(w.mediaPanel.isHidden())


if __name__ == "__main__":
    unittest.main()
