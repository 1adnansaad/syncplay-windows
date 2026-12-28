"""Runs real clients against a real server in memory, on a clock the tests control.

Import this before anything from syncplay: it replaces the Twisted reactor and time.time().
"""
import contextlib
import io
import os
import sys
import tempfile
import time
import types

from twisted.internet import defer, task

clock = task.Clock()
clock.callFromThread = lambda f, *args, **kwargs: f(*args, **kwargs)
clock.run = clock.stop = lambda: None
clock.addSystemEventTrigger = lambda *args, **kwargs: None
sys.modules["twisted.internet.reactor"] = clock
import twisted.internet  # noqa: E402
twisted.internet.reactor = clock
_START = 1700000000.0
time.time = lambda: _START + clock.seconds()
time.monotonic = lambda: clock.seconds()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from twisted.internet.error import ConnectionDone, ConnectionRefusedError  # noqa: E402
from twisted.python.failure import Failure  # noqa: E402

import syncplay.client  # noqa: E402
import syncplay.server  # noqa: E402
from syncplay import constants  # noqa: E402
from syncplay.players.basePlayer import BasePlayer  # noqa: E402
from syncplay.ui.ConfigurationGetter import ConfigurationGetter  # noqa: E402

LATENCY = 0.01


def reset():
    """Forget everything earlier tests left running."""
    for call in list(clock.getDelayedCalls()):
        call.cancel()


def advance(seconds, step=0.05):
    for _ in range(int(round(seconds / step))):
        clock.advance(step)


class Transport(object):
    """One end of an in-memory connection."""
    disconnecting = False

    def __init__(self):
        self.addr = ("server", 1)
        self.protocol = None  # The protocol using this end
        self.peer = None
        self.closed = False

    def write(self, data):
        if not self.closed:
            clock.callLater(LATENCY, self.peer.receive, data)

    def writeSequence(self, data):
        self.write(b"".join(data))

    def receive(self, data):
        if not self.closed:
            self.protocol.dataReceived(data)

    def loseConnection(self):
        if not self.closed:
            self.closed = True
            clock.callLater(LATENCY, self.protocol.connectionLost, Failure(ConnectionDone()))
            clock.callLater(LATENCY, self.peer._closedByPeer)  # After everything already sent

    def _closedByPeer(self):
        if not self.closed:
            self.closed = True
            self.protocol.connectionLost(Failure(ConnectionDone()))

    abortConnection = loseConnection

    def getPeer(self):
        return types.SimpleNamespace(host="127.0.0.1")


class Server(object):
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.links = []
        self.connectionAttempts = 0
        self.start()

    def start(self):
        with contextlib.redirect_stdout(io.StringIO()):  # Welcome message
            self.factory = syncplay.server.SyncFactory(**self.kwargs)
        self.up = True

    def stop(self):
        self.up = False
        self.dropAll()

    def dropAll(self):
        for link in self.links:
            link.loseConnection()
        self.links = []

    def room(self, name="room"):
        return self.factory._roomManager._rooms[name]


class Endpoint(object):
    server = None

    def __init__(self, *args, **kwargs):
        pass

    def connect(self, factory):
        self.server.connectionAttempts += 1
        connecting = clock.callLater(LATENCY, self._connect, factory)
        self.result = defer.Deferred(lambda _: connecting.cancel())
        return self.result

    def _connect(self, factory):
        if not self.server.up:
            self.result.errback(ConnectionRefusedError())
            return
        near, far = Transport(), Transport()
        near.peer, far.peer = far, near
        near.protocol = factory.buildProtocol(None)
        far.protocol = self.server.factory.buildProtocol(None)
        for end in (far, near):
            end.protocol.makeConnection(end)
        self.server.links.append(far)
        self.result.callback(near.protocol)


syncplay.client.HostnameEndpoint = Endpoint
syncplay.client.pem = types.SimpleNamespace(parse_file=lambda path: (_ for _ in ()).throw(ValueError("no TLS")))


class UI(object):
    """Records everything it is told, and accepts every method an interface may have."""
    uiMode = constants.GRAPHICAL_UI_MODE

    def __init__(self, isRoomUI=True, overlay=False):
        self.isRoomUI = isRoomUI
        self.messages, self.errors, self.chat, self.notices, self.countdown, self.statuses = [], [], [], [], [], []
        self.overlay = overlay
        self.dropped = False
        self.client = None

    def addClient(self, client):
        self.client = client

    def showMessage(self, message, noTimestamp=False, isMotd=False):
        self.messages.append(message)

    def showErrorMessage(self, message, criticalerror=False):
        self.errors.append((message, criticalerror))

    def __getattr__(self, name):
        if name.startswith("_") or not self.__dict__.get("isRoomUI") and name in (
                "showChatMessage", "showNotice", "connectionStatusChanged", "autoplayCountdownChanged",
                "showOverlayMessage", "fileChanged"):
            raise AttributeError(name)
        return {
            "showChatMessage": lambda user, message: self.chat.append((user, message)) or self.overlay,
            "showNotice": lambda kind, message: self.notices.append((kind, message)),
            "autoplayCountdownChanged": self.countdown.append,
            "connectionStatusChanged": lambda: self.statuses.append(self.client.connectionStatus if self.client else None),
            "showOverlayMessage": lambda *args: self.overlay,
            "drop": lambda: setattr(self, "dropped", True),
        }.get(name, lambda *args, **kwargs: None)


class Player(BasePlayer):
    """Behaves like VLC: starts playing files by itself."""
    speedSupported = True
    alertOSDSupported = True
    chatOSDSupported = False
    osdMessageSeparator = "; "
    LOAD_TIME = 0.4

    def __init__(self, client):
        self.client = client
        self.path = None
        self.opening = None
        self.paused = True
        self.position = 0.0
        self.since = clock.seconds()
        self.osd = []
        self.brokenFiles = False
        self.seekTime = 0  # Real players confirm a seek before the client answers the server

    @classmethod
    def run(cls, client, playerPath, filePath, args):
        player = cls(client)
        client.initPlayer(player)
        if filePath:
            player.openFile(filePath)

    def now(self):
        return self.position if self.paused else self.position + clock.seconds() - self.since

    def _set(self, position, paused):
        self.position, self.paused, self.since = position, paused, clock.seconds()

    def openFile(self, path, resetPosition=False):
        self.opening = path
        if not self.brokenFiles:
            clock.callLater(self.LOAD_TIME, self._opened, path)

    def _opened(self, path):
        self.path = path
        self._set(0.0, False)
        self.client.updateFile(os.path.basename(path), 3600.0, path)
        self.setPaused(self.client.getGlobalPaused())
        self.setPosition(self.client.getGlobalPosition())

    def setPosition(self, value):
        if self.seekTime:
            clock.callLater(self.seekTime, lambda: self._set(value, self.paused))
        else:
            self._set(value, self.paused)

    def setPaused(self, value):
        self._set(self.now(), value)

    # What the person at the player does
    def userSetPaused(self, value):
        self._set(self.now(), value)

    def userSeek(self, value):
        self._set(value, self.paused)

    def askForStatus(self):
        if self.path:
            self.client.updatePlayerStatus(self.paused, self.now())
        else:
            self.client.updatePlayerStatus(self.client.getGlobalPaused(), self.client.getGlobalPosition())

    def displayMessage(self, message, *args):
        self.osd.append(message)

    def setSpeed(self, value):
        pass

    def setFeatures(self, features):
        pass

    def drop(self):
        pass


_files = tempfile.TemporaryDirectory()


def mediaFile(name):
    path = os.path.join(_files.name, name)
    with open(path, "wb") as f:
        f.write(name.encode("utf-8") * 10)
    return path


class Client(object):
    """A client plus the interface and player it is connected to."""
    def __init__(self, name, server, room="room", roomUI=True, overlay=False, ui=None, **options):
        config = dict(ConfigurationGetter()._config, name=name, room=room, host="server", noStore=True)
        config.update(options)
        self.ui = ui or UI(roomUI, overlay)
        Endpoint.server = server
        self.client = syncplay.client.SyncplayClient(Player, self.ui, config)
        self.ui.addClient(self.client)
        self.sent = []
        self._wiretap()
        self.client.start("server", "8999")

    def _wiretap(self):
        original = self.client.initProtocol

        def initProtocol(protocol):
            send = protocol.sendMessage
            protocol.sendMessage = lambda message: (self.sent.append(message), send(message))
            original(protocol)
        self.client.initProtocol = initProtocol

    @property
    def player(self):
        return self.client._player

    @property
    def user(self):
        return self.client.userlist.currentUser

    def open(self, name):
        """Load a file the ordinary way, as part of the room."""
        self.client.openFile(mediaFile(name))
        advance(2)

    def sentSets(self, name):
        return [message["Set"][name] for message in self.sent if name in message.get("Set", {})]

    def roomChanges(self):
        """Messages which would change the play state or position of others."""
        return [
            message for message in self.sent
            if message.get("State", {}).get("playstate", {}).get("doSeek") or
            message.get("State", {}).get("ignoringOnTheFly", {}).get("client")
        ] + self.sentSets("playlistIndex") + self.sentSets("playlistChange")
