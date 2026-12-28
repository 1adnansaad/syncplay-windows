"""State and actions of the room, shared by the lobby and the overlay."""
import collections
import os
import time

from syncplay import constants, utils
from syncplay.messages import getMessage
from syncplay.ui.room import logic
from syncplay.vendor.Qt import QtCore

ChatEntry = collections.namedtuple("ChatEntry", "time kind username text")  # kind is None for chat messages
Participant = collections.namedtuple("Participant", "name isSelf isOperator ready file match differences offset")

HISTORY_LENGTH = 500  # Messages kept per room
TICK = 250  # Milliseconds


class RoomSession(QtCore.QObject):
    changed = QtCore.Signal()  # People, readiness, files or what the server supports
    connectionChanged = QtCore.Signal()
    countdownChanged = QtCore.Signal()
    entryAdded = QtCore.Signal(object)
    historyReplaced = QtCore.Signal()  # In a different room
    ticked = QtCore.Signal()  # For whatever changes with time. The only regular timer of the interface

    def __init__(self, parent=None):
        super(RoomSession, self).__init__(parent)
        self.client = None
        self.countdown = None  # Seconds until everybody starts playing
        self._histories = {}
        self._historyRoom = None
        self._wasConnected = False
        self._lostConnection = False  # From losing it until being back in the room
        self._timer = QtCore.QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._ticks = 0

    def start(self, client):
        self.client = client
        self._historyRoom = client.getRoom()
        self._timer.start(TICK)

    def stop(self):
        self._timer.stop()

    def _tick(self):
        self._ticks += 1
        if self._ticks % 4 == 0 and self.volumeSupported():
            self.client._player.refreshVolume()
        if self.client.getRoom() != self._historyRoom:
            self._historyRoom = self.client.getRoom()
            self.historyReplaced.emit()
            self.changed.emit()
        self.ticked.emit()

    # Connection

    def isConnected(self):
        return bool(self.client) and self.client.connectionStatus == constants.CONNECTION_CONNECTED

    def needsReconnecting(self):
        return bool(self.client) and not self.isConnected() and (
            self._lostConnection or self.client.connectionStatus != constants.CONNECTION_CONNECTING)

    def connectionText(self):
        status = self.client.connectionStatus if self.client else constants.CONNECTION_CONNECTING
        if status == constants.CONNECTION_CONNECTED:
            return getMessage("room-connected")
        if status == constants.CONNECTION_FAILED:
            return getMessage("room-failed").format(self.client.connectionError or "").strip()
        if status == constants.CONNECTION_WAITING:
            remaining = self.client.connectionAttemptTime - time.time()
            if remaining > 0:
                return getMessage("room-retrying").format(int(remaining) + 1)
            return getMessage("room-reconnecting")
        return getMessage("room-reconnecting" if self._lostConnection else "room-connecting")

    def connectionStatusChanged(self):
        if self.client is None:
            return
        if self._wasConnected and not self._lostConnection and not self.isConnected():
            self._lostConnection = True
            self.addNotice(constants.NOTICE_SYSTEM, getMessage("room-connection-lost-notice"))
        elif self.isConnected():
            self._wasConnected = True
            if self._lostConnection:
                self._lostConnection = False
                self.addNotice(constants.NOTICE_SYSTEM, getMessage("room-reconnected-notice"))
        self.connectionChanged.emit()
        self.changed.emit()

    def reconnect(self):
        self.client.manualReconnect()

    # People

    def participants(self):
        """Everybody in the room, starting with the local user."""
        if not self.client:
            return []
        me = self.client.userlist.currentUser
        others = sorted(user for user in self.client.userlist._users.values() if user.room == me.room and user.username.strip())
        people = [Participant(me.username, True, me.isController(), me.isReady(), me.file, logic.UNKNOWN, [], None)]
        for user in others:
            match, differences = logic.compareFiles(me.file, user.file)
            people.append(Participant(
                user.username, False, user.isController(), user.isReady(), user.file, match, differences,
                self.client.getOffsetOfUser(user.username) if user.file else None))
        return people

    def addPersonActions(self, menu, username):
        """What the menus of the lobby and the overlay have in common."""
        person = next((person for person in self.participants() if person.name == username and not person.isSelf), None)
        if person is None:
            return

        def add(text, play):
            action = menu.addAction(getMessage(text).format(username.replace("&", "&&")))
            action.triggered.connect(lambda: self.client.syncToUser(username, play))
            action.setEnabled(person.offset is not None and self.canControl())
        add("room-sync-to", False)
        add("room-sync-to-and-play", True)
        reason = "room-operators-only" if not self.canControl() else None if person.offset is not None else \
            "room-offset-unavailable" if self.supports("userPositions") or not self.isConnected() else "room-offset-no-server-support"
        if reason:
            menu.addAction(getMessage(reason)).setEnabled(False)

    def supports(self, feature):
        return bool(self.client and self.client.serverFeatures.get(feature))

    def readyState(self):
        me = self.client.userlist.currentUser if self.client else None
        return logic.readyButtonState(
            self.isConnected(), self.supports("readiness"), bool(me and me.file), bool(me and me.isReady()))

    def toggleReady(self):
        if self.readyState() in (logic.READY_ON, logic.READY_OFF):
            self.client.toggleReady()

    def canControl(self):
        return not self.isConnected() or self.client.userlist.currentUser.canControl()

    def autoplayCountdownChanged(self, secondsLeft):
        self.countdown = secondsLeft
        self.countdownChanged.emit()

    # Playback

    def playerName(self):
        name = os.path.splitext(os.path.basename(self.client.getConfig()["playerPath"] or ""))[0]
        return "VLC" if name.lower().startswith("vlc") else name

    def hasFile(self):
        return bool(self.client and self.client.userlist.currentUser.file)

    def localFileName(self):
        """The real name, as the one others see may be hidden."""
        path = self.client.userlist.currentUser.file["path"]
        return path if utils.isURL(path) else os.path.basename(path)

    def isPaused(self):
        return not self.client or bool(self.client.getPlayerPaused())

    def volumeSupported(self):
        return bool(self.client and self.client._player and self.client._player.volumeSupported)

    # Chat

    def history(self):
        return self._histories.setdefault(self._historyRoom, collections.deque(maxlen=HISTORY_LENGTH))

    def _addEntry(self, kind, username, text):
        entry = ChatEntry(time.localtime(), kind, username, text)
        last = self.history()[-1] if self.history() else None
        if kind and last and (last.kind, last.text) == (kind, text) and time.mktime(entry.time) - time.mktime(last.time) < 5:
            return  # Players may report a new file more than once
        self.history().append(entry)
        self.entryAdded.emit(entry)

    def addChatMessage(self, username, text):
        self._addEntry(None, username, text)

    def addNotice(self, kind, text):
        self._addEntry(kind, None, text)

    def canChat(self):
        return self.isConnected() and self.supports("chat")

    def sendChat(self, text):
        """The server sends the message back, which is when it is added to the history."""
        if text.strip() and self.canChat():
            self.client.sendChat(text)
            return True
        return False
