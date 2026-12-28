"""The window for being in a room on Windows.

Menus, dialogs, the shared playlist and whatever else is not about the layout come from MainWindow.
"""
import re
import threading
from functools import wraps

from syncplay.messages import getMessage
from syncplay.ui.gui import MainWindow
from syncplay.ui.room import logic, theme
from syncplay.ui.room.chat import ChatPanel
from syncplay.ui.room.explorer import MediaExplorer
from syncplay.ui.room.hotkeys import Hotkeys
from syncplay.ui.room.lobby import LobbyPanel
from syncplay.ui.room.overlay import Overlay
from syncplay.ui.room.playback import PlaybackPanel
from syncplay.ui.room.session import RoomSession
from syncplay.ui.room.settings import RoomSettings
from syncplay.utils import resourcespath
from syncplay.vendor.Qt import QtCore, QtGui, QtWidgets
from syncplay.vendor.Qt.QtCore import Qt, QSettings

COMPACT_WIDTH = 820
PLAYER_WAIT = 10000  # Milliseconds after which this window no longer waits for the one of the player
BANNER_TIME = 20000  # Milliseconds. Messages stay in the log
ONLY_LOGGED = "vlc-initial-warning", "startTLS-not-supported-server"  # General remarks which come up every time


def onGuiThread(function):
    """For methods which player adapters also call from threads of their own. Those calls return None."""
    @wraps(function)
    def wrapper(self, *args, **kwargs):
        if threading.current_thread() is threading.main_thread():
            return function(self, *args, **kwargs)
        self._callLater.emit(lambda: function(self, *args, **kwargs))
    return wrapper


def card(widget):
    frame = QtWidgets.QFrame()
    frame.setObjectName("card")
    layout = QtWidgets.QVBoxLayout(frame)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(widget)
    return frame


class RoomWindow(MainWindow):
    isRoomUI = True
    _callLater = QtCore.Signal(object)

    def __init__(self, passedBar=None):
        self.session = RoomSession()
        self.overlay = None
        self._starting = True
        self._waitingForPlayer = True  # Its window comes first
        self._stopped = False
        QtWidgets.QApplication.instance().setStyleSheet(theme.styleSheet())
        super(RoomWindow, self).__init__(passedBar)
        self._callLater.connect(lambda function: function())
        # Hiding this window, or closing a dialog meanwhile, must not end Syncplay
        QtWidgets.QApplication.instance().setQuitOnLastWindowClosed(False)
        theme.decorateWindow(self)
        self.hotkeys = Hotkeys()
        self.hotkeys.pressed.connect(self._hotkeyPressed)
        self.hotkeys.conflictsChanged.connect(self._showHotkeyConflicts)
        self._addTrayIcon()
        self.session.ticked.connect(self._updateHeader)
        self.session.connectionChanged.connect(self._updateHeader)
        self._updateHeader()
        from twisted.internet import reactor  # Later than this module, so that the Qt reactor is installed by then
        reactor.addSystemEventTrigger("before", "shutdown", self._shutDown)

    def show(self):
        if not self._waitingForPlayer:
            super(RoomWindow, self).show()

    def _stopWaiting(self):
        if self._waitingForPlayer and not self._stopped:
            self._waitingForPlayer = False
            self.show()
            self.raise_()
            self.activateWindow()

    # Layout

    def addMainFrame(self, window):
        """Called by MainWindow once its own widgets exist. Those which are still needed are moved."""
        theme.prepareWindow(self)
        root = QtWidgets.QWidget()
        root.setObjectName("roomRoot")
        layout = QtWidgets.QVBoxLayout(root)
        layout.setContentsMargins(12, 8, 12, 12)
        layout.setSpacing(8)
        layout.addLayout(self._createHeader())
        layout.addWidget(self._createBanner())

        self.explorer = MediaExplorer(self.session)
        self.explorer.loadRequested.connect(self._loadLocally)
        self.explorer.playlistRequested.connect(self._addToPlaylist)
        self.playback = PlaybackPanel(self.session)
        self.lobby = LobbyPanel(self.session, self.autoplayFrame)
        self.lobby.selectMedia.connect(self._selectMedia)
        self.lobby.personMenuRequested.connect(self._openPersonMenu)
        self.lobby.personActivated.connect(self._activatePerson)
        self.chat = ChatPanel(self.session, self.chatInput, self.chatButton)
        self.chat.unreadChanged.connect(self._showUnread)

        self.mediaPanel = QtWidgets.QWidget()
        media = QtWidgets.QVBoxLayout(self.mediaPanel)
        media.setContentsMargins(0, 0, 0, 0)
        media.setSpacing(8)
        media.addWidget(card(self.explorer), 1)
        media.addWidget(card(self.playback))
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setDrawBase(False)
        self.tabs.addTab(self.chat, getMessage("room-tab-chat"))
        self.tabs.addTab(self._padded(self.playlistGroup), getMessage("room-tab-playlist"))
        self.tabs.addTab(self._padded(self.roomFrame, self.listTreeView), getMessage("room-tab-rooms"))
        self.tabs.addTab(self._padded(self.outputbox), getMessage("room-tab-log"))
        self.lobbySplitter = QtWidgets.QSplitter(Qt.Vertical)
        self.lobbySplitter.addWidget(card(self.lobby))
        self.lobbySplitter.addWidget(card(self.tabs))
        self.lobbySplitter.setStretchFactor(1, 1)
        self.panels = QtWidgets.QSplitter(Qt.Horizontal)
        self.panels.addWidget(self.mediaPanel)
        self.panels.addWidget(self.lobbySplitter)
        self.panels.setStretchFactor(0, 3)
        self.panels.setStretchFactor(1, 2)
        for splitter in (self.panels, self.lobbySplitter):
            splitter.setChildrenCollapsible(False)
            splitter.setHandleWidth(8)
        self.mediaPanel.setMinimumWidth(320)
        self.lobbySplitter.setMinimumWidth(300)
        layout.addWidget(self.panels, 1)
        self.setCentralWidget(root)
        self.setMinimumSize(380, 420)
        # Still used by MainWindow for its state, but not shown
        for unused in (self.topSplit, self.bottomFrame, self.menuBar, self.readyPushButton):
            unused.setParent(None)
            unused.hide()
        self.playbackAction.setVisible(False)

    @staticmethod
    def _padded(*widgets):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(8, 4, 8, 8)
        for widget in widgets:
            layout.addWidget(widget)
            widget.show()
        return page

    def _createHeader(self):
        self.roomTitle = theme.label(style="title")
        self.roomTitle.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.connectionLabel = theme.label()
        self.connectionLabel.setAccessibleName(getMessage("room-connecting"))
        self.latencyLabel = theme.label(style="subtle")
        self.latencyLabel.setToolTip(getMessage("room-latency-tooltip"))
        self.reconnectButton = QtWidgets.QPushButton(getMessage("room-reconnect-now"))
        self.reconnectButton.clicked.connect(self.session.reconnect)
        self.reconnectButton.hide()
        self.panelButtons = []
        group = QtWidgets.QButtonGroup(self)
        for text in ("room-panel-media", "room-panel-lobby"):
            button = QtWidgets.QToolButton()
            button.setObjectName("flat")
            button.setText(getMessage(text))
            button.setCheckable(True)
            button.setFocusPolicy(Qt.StrongFocus)
            button.clicked.connect(self._applyWidth)
            group.addButton(button)
            self.panelButtons.append(button)
        self.panelButtons[1].setChecked(True)
        self.settingsButton = theme.glyphButton("settings", getMessage("room-settings"))
        self.settingsButton.clicked.connect(self.openRoomSettings)
        self.moreButton = theme.glyphButton("more", getMessage("room-more"))
        self.moreMenu = QtWidgets.QMenu(self)
        for menu in (self.fileMenu, self.playbackMenu, self.advancedMenu, self.windowMenu, self.helpMenu):
            self.moreMenu.addMenu(menu)
        self.moreButton.setMenu(self.moreMenu)
        self.moreButton.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        header = QtWidgets.QHBoxLayout()
        header.setSpacing(6)
        header.addWidget(self.roomTitle, 1)
        for button in self.panelButtons:
            header.addWidget(button)
        for widget in (
                self.connectionLabel, self.latencyLabel, self.sslButton, self.reconnectButton, self.settingsButton, self.moreButton):
            header.addWidget(widget)
        return header

    def _createBanner(self):
        self.banner = QtWidgets.QFrame()
        self.banner.setObjectName("banner")
        self.bannerText = theme.label()
        self.bannerText.setWordWrap(True)
        self.bannerText.setTextInteractionFlags(Qt.TextSelectableByMouse)
        dismiss = theme.glyphButton("close", getMessage("room-dismiss"))
        dismiss.clicked.connect(self.banner.hide)
        row = QtWidgets.QHBoxLayout(self.banner)
        row.setContentsMargins(12, 4, 4, 4)
        row.addWidget(self.bannerText, 1)
        row.addWidget(dismiss)
        self.banner.hide()
        self._bannerTimer = QtCore.QTimer(self)
        self._bannerTimer.setSingleShot(True)
        self._bannerTimer.timeout.connect(self.banner.hide)
        return self.banner

    def _applyWidth(self):
        compact = self.width() < COMPACT_WIDTH
        for button in self.panelButtons:
            button.setVisible(compact)
        self.mediaPanel.setVisible(not compact or self.panelButtons[0].isChecked())
        self.lobbySplitter.setVisible(not compact or self.panelButtons[1].isChecked())

    def resizeEvent(self, event):
        super(RoomWindow, self).resizeEvent(event)
        self._applyWidth()

    def _updateHeader(self):
        session = self.session
        if not session.client:
            return
        room = session.client.getRoom() or ""
        self.roomTitle.setText(room)
        self.roomTitle.setToolTip(room)
        connected = session.isConnected()
        text = session.connectionText()
        self.connectionLabel.setText(("\u25cf " if connected else "\u25cb ") + text)
        self.connectionLabel.setAccessibleName(text)
        colour = theme.LEVELS[logic.IN_SYNC if connected else logic.CLOSE]
        if self.connectionLabel.property("colour") != colour:
            self.connectionLabel.setProperty("colour", colour)
            self.connectionLabel.setStyleSheet("color: {};".format(colour))
        latency = session.client.getLatency() if connected else None
        self.latencyLabel.setText(getMessage("room-latency").format(int(latency * 1000 + 0.5)) if latency is not None else "")
        self.latencyLabel.setVisible(latency is not None)
        self.reconnectButton.setVisible(session.needsReconnecting())
        if self.windowTitle() != "{} \u2013 Syncplay".format(room):
            self.setWindowTitle("{} \u2013 Syncplay".format(room))

    def _showUnread(self, count):
        title = getMessage("room-tab-chat")
        self.tabs.setTabText(0, "{} ({})".format(title, count) if count else title)
        lobby = getMessage("room-panel-lobby")
        self.panelButtons[1].setText("{} ({})".format(lobby, count) if count else lobby)

    def changeEvent(self, event):
        super(RoomWindow, self).changeEvent(event)
        if event.type() == QtCore.QEvent.ActivationChange and hasattr(self, "chat") and not self._stopped:
            self.chat.markRead()

    # Called by the client

    def addClient(self, client):
        self.session.start(client)
        super(RoomWindow, self).addClient(client)
        self.overlay = Overlay(self.session, self.config)
        self.overlay.attachmentChanged.connect(self._playerWindowChanged)
        QtCore.QTimer.singleShot(PLAYER_WAIT, self._stopWaiting)
        self._configureHotkeys()
        self._starting = False
        self._updateHeader()
        self.session.changed.emit()

    def _playerWindowChanged(self):
        self.hotkeys.setPlayerProcesses(self.overlay.playerProcesses)
        if self.overlay.playerWindow:
            self._stopWaiting()

    def setFeatures(self, featureList):
        self.playlistGroup.setEnabled(True)  # MainWindow only ever disables, but reconnecting may lead to a different server
        super(RoomWindow, self).setFeatures(featureList)
        self.chatFrame.setEnabled(True)  # See ChatPanel
        self.session.changed.emit()

    def connectionStatusChanged(self):
        self.session.connectionStatusChanged()

    def autoplayCountdownChanged(self, secondsLeft):
        self.session.autoplayCountdownChanged(secondsLeft)

    def fileChanged(self):
        self.session.changed.emit()

    def playerChanged(self):
        self.session.changed.emit()
        if self.session.client and self.session.client.playerIsClosed and (not self.isVisible() or self.isMinimized()):
            self._bringBack()  # Otherwise there is nothing left to see of Syncplay

    def addPersonActions(self, menu, username):
        self.session.addPersonActions(menu, username)

    def showUserList(self, currentUser, rooms):
        super(RoomWindow, self).showUserList(currentUser, rooms)
        self.session.changed.emit()

    def updateRoomName(self, room=""):
        super(RoomWindow, self).updateRoomName(room)
        self._updateHeader()

    @onGuiThread
    def showMessage(self, message, noTimestamp=False, isMotd=False):
        super(RoomWindow, self).showMessage(message, noTimestamp, isMotd)

    @onGuiThread
    def showErrorMessage(self, message, criticalerror=False):
        if criticalerror:
            self._stopWaiting()
        super(RoomWindow, self).showErrorMessage(message, criticalerror)
        if not criticalerror and not self._starting and message not in map(getMessage, ONLY_LOGGED):
            self.bannerText.setText(re.sub(r"</?a\b[^>]*>", "", str(message)))  # Some contain links for the log
            self.banner.show()
            self._bannerTimer.start(BANNER_TIME)

    @onGuiThread
    def showNotice(self, kind, message):
        self.session.addNotice(kind, message)

    @onGuiThread
    def showChatMessage(self, username, message):
        self.session.addChatMessage(username, message)
        return self.overlay.isUsable()

    @onGuiThread
    def showOverlayMessage(self, message, duration, OSDType, mood):
        return bool(self.overlay) and self.overlay.showMessage(message, duration)

    def drop(self):
        self._shutDown()
        self.close()

    # Actions

    def _loadLocally(self, path):
        self.banner.hide()
        self._syncplayClient.loadLocalFile(path)

    def _addToPlaylist(self, paths):
        for path in paths:
            self.addFileToPlaylist(path)
        self.tabs.setCurrentIndex(1)

    def _selectMedia(self):
        self.panelButtons[0].setChecked(True)
        self._applyWidth()
        self.explorer.views.currentWidget().setFocus()

    def _findPerson(self, username):
        """The entry in the list of all rooms, for which MainWindow has the menu."""
        for row in range(self.listTreeModel.rowCount()):
            room = self.listTreeModel.item(row)
            if room.text() == self._syncplayClient.getRoom():
                for userRow in range(room.rowCount()):
                    if room.child(userRow).text() == username:
                        return room.child(userRow).index()
        return None

    def _openPersonMenu(self, username, position):
        index = self._findPerson(username)
        if index:
            self.listTreeView.setCurrentIndex(index)
            self.openRoomMenu(self.listTreeView.viewport().mapFromGlobal(position))

    def _activatePerson(self, username):
        index = self._findPerson(username)
        if index:
            self.roomClicked(index)

    def sendChatMessage(self):
        if self.session.canChat() or self.chatInput.text().startswith("/"):  # Otherwise the text is kept for later
            super(RoomWindow, self).sendChatMessage()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if urls and urls[0].isLocalFile():
            event.setDropAction(Qt.CopyAction)  # Avoids the file being deleted
            event.accept()
            self.explorer.openDropped(urls[0].toLocalFile())

    # Settings and hotkeys

    def openRoomSettings(self):
        self.hotkeys.setSuspended(True)
        try:
            dialog = RoomSettings(self, self.config, self.hotkeys.isTaken)
            if dialog.exec_() == QtWidgets.QDialog.Accepted:
                self._applySettings(dialog.changes(self.config))
        finally:
            self.hotkeys.setSuspended(False)

    def _applySettings(self, changes):
        from syncplay.ui.ConfigurationGetter import ConfigurationGetter
        for option, value in changes.items():
            ConfigurationGetter().setConfigOption(option, value)
            self.config[option] = value
        self.overlay.configure(self.config["overlayEnabled"], self.config["overlayHoldTime"], self.config["overlayFadeSeconds"])
        self._configureHotkeys()

    def _configureHotkeys(self):
        hotkeys = logic.effectiveHotkeys(self.config["hotkeys"])
        self.hotkeys.configure(self.config["hotkeysEnabled"], self.config["hotkeysEverywhere"], hotkeys)
        text = hotkeys["toggleWindow"] if self.config["hotkeysEnabled"] else ""
        self.trayIcon.setToolTip("Syncplay" + (" ({})".format(text) if text else ""))
        self.overlay.setShortcuts({action: hotkeys[action] for action in self.hotkeys.working()})

    def _showHotkeyConflicts(self):
        hotkeys = logic.effectiveHotkeys(self.config["hotkeys"])
        if self.overlay:
            self.overlay.setShortcuts({action: hotkeys[action] for action in self.hotkeys.working()})
        for action in self.hotkeys.conflicts:
            self.showErrorMessage("{}: {}".format(hotkeys[action], getMessage("room-hotkey-conflict")))

    def _hotkeyPressed(self, action):
        if self._stopped:
            return
        if action == "toggleOverlay":
            self._applySettings({"overlayEnabled": not self.config["overlayEnabled"]})
        elif action == "revealOverlay":
            self.overlay.reveal()
        elif action == "overlayChat":
            self.overlay.openChat()
        elif action == "reconnect":
            if not self.session.isConnected():
                self.session.reconnect()
        elif action == "toggleReady":
            state = self.session.readyState()
            self.session.toggleReady()
            if state in (logic.READY_ON, logic.READY_OFF):  # The overlay only lists the others
                self.overlay.showMessage(getMessage("room-user-not-ready" if state == logic.READY_ON else "room-user-ready"), 3)
        elif action == "toggleShortcuts":
            self.overlay.toggleShortcuts()
        elif action == "toggleWindow":
            self.toggleWindow()

    # Hiding

    def _addTrayIcon(self):
        self.trayIcon = QtWidgets.QSystemTrayIcon(QtGui.QIcon(resourcespath + "syncplay.png"), self)
        self.trayMenu = QtWidgets.QMenu()
        self.trayMenu.addAction(getMessage("room-tray-show"), self.toggleWindow)
        self.trayMenu.addAction(getMessage("exit-menu-label").replace("&", ""), self.close)
        self.trayIcon.setContextMenu(self.trayMenu)
        self.trayIcon.activated.connect(
            lambda reason: self.toggleWindow() if reason == QtWidgets.QSystemTrayIcon.Trigger else None)
        self.trayIcon.show()
        self.windowMenu.addAction(getMessage("room-tray-show"), self.toggleWindow)

    def toggleWindow(self):
        self._waitingForPlayer = False
        if self.isVisible() and not self.isMinimized() and (self.isActiveWindow() or QtWidgets.QApplication.activeWindow() is None):
            if QtWidgets.QSystemTrayIcon.isSystemTrayAvailable():
                self.hide()
            else:  # Otherwise there might be no way back
                self.showMinimized()
        else:
            self._bringBack()

    def _bringBack(self):
        self._waitingForPlayer = False
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    # Saved layout, and the end

    def loadSettings(self):
        super(RoomWindow, self).loadSettings()
        settings = QSettings("Syncplay", "RoomWindow")
        geometry = settings.value("geometry", None)
        if not (geometry and self.restoreGeometry(geometry)):
            self.resize(1100, 720)
        for name, splitter in (("panels", self.panels), ("lobby", self.lobbySplitter)):
            state = settings.value(name, None)
            if state:
                splitter.restoreState(state)
        self.panelButtons[0 if settings.value("compactPanel", "lobby") == "media" else 1].setChecked(True)
        self._applyWidth()

    def saveSettings(self):
        super(RoomWindow, self).saveSettings()
        settings = QSettings("Syncplay", "RoomWindow")
        settings.setValue("geometry", self.saveGeometry())
        settings.setValue("panels", self.panels.saveState())
        settings.setValue("lobby", self.lobbySplitter.saveState())
        settings.setValue("compactPanel", "media" if self.panelButtons[0].isChecked() else "lobby")
        self.explorer.saveSettings()

    def _shutDown(self):
        if self._stopped:
            return
        self._stopped = True
        self.saveSettings()
        self.session.stop()
        self.hotkeys.stop()
        self.trayIcon.hide()
        if self.overlay:
            self.overlay.stop()

    def closeEvent(self, event):
        self._shutDown()
        self.exitSyncplay()
