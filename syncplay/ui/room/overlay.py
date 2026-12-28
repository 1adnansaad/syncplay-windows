"""Room status and chat on top of the window of the player.

Each surface is a window of its own, placed directly above the player in the order of windows, so that
other programs cover it just like they cover the player. Where it is only depends on the screen, so nothing
moves when the player is resized or leaves fullscreen. The player does not own the surfaces, since that
would tie the input of both processes together and let a hanging player freeze Syncplay.
"""
import os
import time
from ctypes import wintypes

from syncplay import constants
from syncplay.messages import getMessage
from syncplay.ui.room import logic, theme, winapi
from syncplay.vendor.Qt import QtCore, QtGui, QtWidgets
from syncplay.vendor.Qt.QtCore import Qt

MARGIN = 20
WIDTH = 300
CHAT_WIDTH = 420
MAX_PEOPLE = 8
CHAT_LINES = 5
CHAT_AGE = 60  # Seconds for which messages are repeated when the overlay comes back
SHORTCUTS_EXTRA_TIME = 7  # Secs - to read the list, before it fades with the rest of the overlay
ACRYLIC_TINT = 10  # Of 255, so that the colours of the film come through
SEARCH_INTERVAL = 1.0


class Surface(QtWidgets.QWidget):
    def __init__(self, width, interactive=False, focusable=False):
        # Not Qt.FramelessWindowHint, as Qt would then draw the window in a way for which Windows has no acrylic
        flags = Qt.Tool | Qt.CustomizeWindowHint
        if not interactive:
            flags |= Qt.WindowTransparentForInput
        if not focusable:
            flags |= Qt.WindowDoesNotAcceptFocus
        super(Surface, self).__init__(None, flags)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle("Syncplay")
        self.preferredWidth = width
        self.column = QtWidgets.QVBoxLayout(self)
        self.column.setContentsMargins(14, 10, 14, 10)
        self.column.setSpacing(4)
        self.setStyleSheet(
            "QWidget {{ color: white; font-size: 14px; }} QLineEdit {{ background: rgba(0, 0, 0, 70); "
            "border: 1px solid rgba(255, 255, 255, 60); border-bottom: 1px solid rgba(255, 255, 255, 140); border-radius: 4px; "
            "padding: 6px 8px; }}"
            "QLineEdit:focus {{ border-bottom: 2px solid {accent}; }}"
            "QPushButton {{ background: rgba(255, 255, 255, 25); border: 1px solid rgba(255, 255, 255, 60); border-radius: 4px; "
            "padding: 6px 12px; }}"
            "QPushButton:hover {{ background: rgba(255, 255, 255, 45); }}".format(accent=theme.OVERLAY_ACCENT))
        hwnd = int(self.winId())
        winapi.setWindowAttribute(hwnd, winapi.DWMWA_USE_IMMERSIVE_DARK_MODE, True)
        self.hasAcrylic = theme.usesBackdrop() and winapi.setWindowAttribute(
            hwnd, winapi.DWMWA_SYSTEMBACKDROP_TYPE, winapi.DWMSBT_TRANSIENTWINDOW)
        if self.hasAcrylic:
            winapi.setWindowAttribute(hwnd, winapi.DWMWA_WINDOW_CORNER_PREFERENCE, winapi.DWMWCP_ROUND)
            winapi.extendFrame(hwnd)
        winapi.updateFrame(hwnd)

    def nativeEvent(self, eventType, message):
        if bytes(eventType) == b"windows_generic_MSG":
            details = wintypes.MSG.from_address(int(message))
            if details.message == winapi.WM_NCCALCSIZE and details.wParam:
                return True, 0  # No room for a frame
            if details.message == winapi.WM_NCACTIVATE:
                return True, winapi.lookActive(details.hWnd)
        return False, 0

    def showEvent(self, event):
        super(Surface, self).showEvent(event)
        winapi.lookActive(int(self.winId()))

    def paintEvent(self, event):
        # A style sheet does not paint the background of a translucent window
        painter = QtGui.QPainter(self)
        if self.hasAcrylic:  # Windows cuts the corners
            painter.fillRect(self.rect(), QtGui.QColor(20, 20, 20, ACRYLIC_TINT))
            return
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        painter.setPen(QtGui.QColor(255, 255, 255, 40))
        painter.setBrush(QtGui.QColor(28, 28, 28, 225))
        painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 8, 8)

    def text(self, bold=False):
        label = QtWidgets.QLabel()
        label.setWordWrap(True)
        font = label.font()
        font.setBold(bold)
        label.setFont(font)
        shadow = QtWidgets.QGraphicsDropShadowEffect(label)  # To be readable on a bright scene
        shadow.setBlurRadius(6)
        shadow.setOffset(0, 0)
        shadow.setColor(QtGui.QColor(0, 0, 0))
        label.setGraphicsEffect(shadow)
        self.column.addWidget(label)
        return label

    def sizeFor(self, width):
        self.column.activate()
        height = self.column.heightForWidth(width) if self.column.hasHeightForWidth() else self.column.sizeHint().height()
        return width, max(height, self.column.minimumSize().height())


def coloured(text, colour, bold=False):
    """The only place where the overlay makes markup, so everything has to be escaped here."""
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", " ")
    return '<span style="color:{}{}">{}</span>'.format(colour, ";font-weight:600" if bold else "", text)


class ChatInput(QtWidgets.QLineEdit):
    """Closes when the key is released, because the player would otherwise still receive the release or a repeat."""
    submitted = QtCore.Signal(str)
    dismissed = QtCore.Signal()

    def __init__(self):
        super(ChatInput, self).__init__()
        self._closingKey = None

    def keyPressEvent(self, event):
        if self._closingKey is not None:
            return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Escape):
            if not event.isAutoRepeat():
                self._closingKey = event.key()
                if event.key() != Qt.Key_Escape and self.text().strip():
                    self.submitted.emit(self.text())
            return
        super(ChatInput, self).keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() == self._closingKey and not event.isAutoRepeat():
            self._closingKey = None
            self.dismissed.emit()
        else:
            super(ChatInput, self).keyReleaseEvent(event)

    def keepOpen(self):
        self._closingKey = None


class Overlay(QtCore.QObject):
    attachmentChanged = QtCore.Signal()

    def __init__(self, session, config):
        super(Overlay, self).__init__()
        self.session = session
        self.visibility = logic.OverlayVisibility(
            config["overlayEnabled"], config["overlayHoldTime"], config["overlayFadeSeconds"])
        self.playerWindow = None
        self.playerProcesses = set()
        self._playerProcess = None
        self._hooks = []
        self._lastSearch = 0
        self._message = None  # (text, until)
        self._lastNotice = None
        self._shownStatus = self._shownChat = None
        self._wasPaused = None

        self.status = Surface(WIDTH, interactive=True)  # For the menu of the people
        self.title = self.status.text()
        self.people = self.status.text()
        self.people.setContextMenuPolicy(Qt.CustomContextMenu)
        self.people.customContextMenuRequested.connect(self._openPersonMenu)
        self._listedPeople = []
        self._menu = None
        self.message = self.status.text()
        self.actions = Surface(WIDTH, interactive=True)
        self.reconnectButton = QtWidgets.QPushButton(getMessage("room-reconnect-now"))
        self.reconnectButton.setFocusPolicy(Qt.NoFocus)
        self.reconnectButton.clicked.connect(session.reconnect)
        self.actions.column.addWidget(self.reconnectButton)
        self.chat = Surface(CHAT_WIDTH)
        self.lines = self.chat.text()
        self.entry = Surface(CHAT_WIDTH, interactive=True, focusable=True)
        self.input = ChatInput()
        self.input.setAccessibleName(getMessage("room-chat-placeholder"))
        self.input.submitted.connect(self._send)
        self.input.dismissed.connect(lambda: self.closeChat())
        self.entry.column.addWidget(self.input)
        self.shortcuts = Surface(WIDTH)
        self.shortcutList = self.shortcuts.text()
        self.shortcutList.setWordWrap(False)  # As wide as it needs to be
        self._shortcuts = {}
        self._listsShortcuts = False
        self.surfaces = (self.status, self.actions, self.chat, self.entry, self.shortcuts)
        self._handles = tuple(int(surface.winId()) for surface in self.surfaces)

        self._fadeTimer = QtCore.QTimer(self)
        self._fadeTimer.setSingleShot(True)
        self._fadeTimer.setTimerType(Qt.PreciseTimer)
        self._fadeTimer.timeout.connect(self._show)
        session.ticked.connect(self._tick)
        session.changed.connect(self._show)
        session.connectionChanged.connect(self._connectionChanged)
        session.countdownChanged.connect(self._countdownChanged)
        session.entryAdded.connect(self._entryAdded)
        session.historyReplaced.connect(lambda: self.reveal())
        QtWidgets.QApplication.instance().focusWindowChanged.connect(self._focusChanged)

    # Settings and requests from outside

    def configure(self, enabled, hold, fade):
        self.visibility.hold, self.visibility.fade = hold, fade
        if enabled != self.visibility.enabled:
            self.visibility.setEnabled(enabled, time.monotonic())
            if not enabled:
                self.closeChat()
        self._show()

    def setShortcuts(self, shortcuts):
        """Action to hotkey, only those which work."""
        self._shortcuts = shortcuts
        if "toggleShortcuts" not in shortcuts:  # Nothing left to close the list with
            self._listsShortcuts = False
        self._updateShortcuts()
        self._show()

    def toggleShortcuts(self):
        if self.visibility.enabled:
            self._listsShortcuts = not self._listsShortcuts
            self.visibility.reveal(time.monotonic() + (SHORTCUTS_EXTRA_TIME if self._listsShortcuts else 0))
            self._updateShortcuts()
            self._show()

    def _updateShortcuts(self):
        isOpen = self._listsShortcuts
        rows = [(self._shortcuts.get("toggleShortcuts", ""), getMessage("room-shortcuts-hide" if isOpen else "room-shortcuts-show"))]
        if isOpen:
            rows += [(keys, getMessage("room-hotkey-" + action)) for action, keys in self._shortcuts.items() if action != "toggleShortcuts"]
        self.shortcutList.setText("<table>{}</table>".format("".join(
            "<tr><td style=\"padding-right:12px\">{}</td><td>{}</td></tr>".format(
                coloured(keys, theme.TEXT_ON_VIDEO, bold=True), coloured(text, theme.TEXT_ON_VIDEO)) for keys, text in rows)))
        self.shortcuts.preferredWidth = self.shortcuts.column.sizeHint().width()

    def reveal(self):
        self.visibility.reveal(time.monotonic())
        self._show()

    def isUsable(self):
        """Whether the user sees what is shown here, so that the player does not have to show it as well."""
        return self.visibility.enabled and self.playerWindow is not None and winapi.isShown(self.playerWindow)

    def showMessage(self, text, duration):
        """Messages Syncplay would otherwise show in the player."""
        if not self.isUsable():
            return False
        if text != self._lastNotice:  # Those are shown with the chat
            isNew = self._message is None or self._message[0] != text
            self._message = (text, time.monotonic() + duration)
            if isNew:  # Some are repeated every second
                self.reveal()
        self._lastNotice = None
        return True

    def openChat(self):
        if not self.visibility.enabled or not self._findPlayer(force=True) or not winapi.isShown(self.playerWindow):
            return False
        self.input.setMaxLength(constants.MAX_CHAT_MESSAGE_LENGTH)
        self._startTyping()
        winapi.activate(self._handles[3])
        self.entry.activateWindow()
        return True

    def _startTyping(self):
        self.visibility.stayWhile("typing", True, time.monotonic())
        self.input.setFocus()
        self._show()

    def closeChat(self, returnFocus=True):
        if not self.visibility.isStayingWhile("typing"):
            return
        hadFocus = winapi.foregroundWindow() == self._handles[3]
        if returnFocus and hadFocus and self.playerWindow:
            winapi.activate(self.playerWindow)  # Before hiding, as Windows would otherwise pick a window
        self.input.keepOpen()
        self.visibility.stayWhile("typing", False, time.monotonic())
        self._show()

    def _send(self, text):
        if self.session.sendChat(text):
            self.input.clear()
        else:
            self.input.keepOpen()

    def _focusChanged(self, window):
        typing = self.visibility.isStayingWhile("typing")
        if window is not None and window == self.entry.windowHandle():
            if not typing and winapi.foregroundWindow() == self._handles[3]:  # Clicked while it was waiting there
                self._startTyping()
        elif typing:
            # Later, as this also happens briefly while the input is being activated
            QtCore.QTimer.singleShot(150, self._closeWithoutFocus)

    def _closeWithoutFocus(self):
        if winapi.foregroundWindow() != self._handles[3]:
            self.closeChat(returnFocus=False)

    # Events

    def _tick(self):
        self._findPlayer()
        now = time.monotonic()
        if self._menu and self._menu.isVisible() and winapi.windowProcess(winapi.foregroundWindow()) != os.getpid():
            self._menu.close()
        paused = self.session.hasFile() and self.session.isPaused()
        self.visibility.stayWhile("paused", paused, now)
        self.visibility.stayWhile("reconnecting", self.session.needsReconnecting(), now)
        self._show()

    def _connectionChanged(self):
        self._tick()

    def _countdownChanged(self):
        if self.session.countdown is not None:
            self.reveal()
        self._show()

    def _entryAdded(self, entry):
        self._lastNotice = entry.text if entry.kind else None
        self.reveal()

    def _updateInput(self):
        self.input.setPlaceholderText(getMessage(
            ("room-overlay-chat-placeholder" if self.visibility.isStayingWhile("typing") else "room-chat-placeholder")
            if self.session.canChat() else
            "room-chat-disabled" if self.session.isConnected() else "room-chat-offline"))

    # The menu of somebody in the list

    def _openPersonMenu(self, position):
        row = position.y() * self.people.text().count("<tr>") // max(self.people.height(), 1)  # All are equally high
        if not 0 <= row < len(self._listedPeople):
            return
        menu = QtWidgets.QMenu()
        menu.setWindowFlag(Qt.WindowStaysOnTopHint)  # Above a player in fullscreen
        self.session.addPersonActions(menu, self._listedPeople[row])
        if menu.isEmpty():
            return
        self._menu = menu
        menu.aboutToHide.connect(self._menuClosed)
        self.visibility.stayWhile("menu", True, time.monotonic())
        self._show()
        menu.popup(self.people.mapToGlobal(position))
        winapi.activate(int(menu.winId()))  # For the keyboard, and to notice clicks somewhere else

    def _menuClosed(self):
        self.visibility.stayWhile("menu", False, time.monotonic())
        if self.playerWindow and winapi.windowProcess(winapi.foregroundWindow()) == os.getpid():
            winapi.activate(self.playerWindow)
        self._show()

    # Following the player

    def _findPlayer(self, force=False):
        now = time.monotonic()
        if not force and self.playerWindow and winapi.user32.IsWindow(self.playerWindow) and now < self._lastSearch + SEARCH_INTERVAL:
            return True
        if not force and now < self._lastSearch + SEARCH_INTERVAL / 2:
            return bool(self.playerWindow)
        self._lastSearch = now
        player = self.session.client._player if self.session.client else None
        window = player.getWindowHandle() if player else None
        process = player.getProcessId() if player else None
        if process is None and window:
            process = winapi.windowProcess(window)
        processes = winapi.processTree(process) if process else set()
        found = window if window and winapi.user32.IsWindow(window) else winapi.findPlayerWindow(processes)
        if found is None and self.playerWindow and winapi.user32.IsWindow(self.playerWindow):
            found = self.playerWindow  # E.g. minimized
        if process != self._playerProcess:
            self._removeHooks()
            self._playerProcess = process
            if process:
                for first, last, pid in (
                        (winapi.EVENT_OBJECT_DESTROY, winapi.EVENT_OBJECT_LOCATIONCHANGE, winapi.windowProcess(found) if found else process),
                        (winapi.EVENT_SYSTEM_FOREGROUND, winapi.EVENT_SYSTEM_FOREGROUND, 0),
                        (winapi.EVENT_SYSTEM_MINIMIZESTART, winapi.EVENT_SYSTEM_MINIMIZEEND, 0)):
                    self._hooks.append(winapi.WinEventHook(self._playerEvent, first, last, pid))
        if found != self.playerWindow or processes != self.playerProcesses:
            isNew = found is not None and self.playerWindow is None
            self.playerWindow, self.playerProcesses = found, processes
            self.attachmentChanged.emit()
            if isNew:
                self.reveal()
        return bool(found)

    def _playerEvent(self, event, hwnd, idObject):
        if event == winapi.EVENT_SYSTEM_FOREGROUND:
            self._show()
        elif idObject == 0 and hwnd == self.playerWindow:
            if event == winapi.EVENT_OBJECT_DESTROY:
                self.playerWindow = None
                self._lastSearch = 0
            self._show()
        elif idObject == 0 and event == winapi.EVENT_OBJECT_SHOW:
            self._lastSearch = 0  # Perhaps a window for the video

    def _removeHooks(self):
        for hook in self._hooks:
            hook.remove()
        self._hooks = []

    # Showing

    def _show(self):
        now = time.monotonic()
        self._fadeTimer.stop()
        opacity = self.visibility.opacity(now)
        screen = winapi.monitorRect(self.playerWindow) if self.playerWindow and winapi.isShown(self.playerWindow) else None
        if opacity == 0.0 and self._listsShortcuts:
            self._listsShortcuts = False
            self._updateShortcuts()
        if opacity == 0.0 or not screen:
            for surface in self.surfaces:
                if surface.isVisible():
                    surface.hide()
        else:
            # Nothing to watch, and nothing else on the screen to talk to each other with
            offerChat = self.visibility.isStayingWhile("paused") and self.session.canChat() and winapi.isFullscreen(self.playerWindow)
            self._updateInput()
            self._updateStatus(now)
            self._updateChat(offerChat)
            self._place(screen, opacity, offerChat or self.visibility.isStayingWhile("typing"))
        change = self.visibility.nextChange(now)
        if change is not None:
            self._fadeTimer.start(int(change * 1000) + 1)

    def _updateStatus(self, now):
        session = self.session
        if self._message and now > self._message[1]:
            self._message = None
        people = [
            (person.name, logic.formatOffset(person.offset), theme.OVERLAY_LEVELS[logic.offsetLevel(person.offset)],
             "\u2713 " if person.ready and person.file else "")
            for person in session.participants() if not person.isSelf]
        message = getMessage("room-countdown").format(session.countdown) if session.countdown is not None \
            else self._message[0] if self._message else ""
        shown = (session.client.getRoom(), session.isConnected(), session.connectionText(), people, message)
        if shown == self._shownStatus:
            return
        self._shownStatus = shown
        self.title.setText("<table width=\"100%\"><tr><td>{}</td><td align=\"right\">{}</td></tr></table>".format(
            coloured(self._shorten(session.client.getRoom()), theme.TEXT_ON_VIDEO, bold=True), coloured(
                ("\u25cf\u00a0" if session.isConnected() else "\u25cb\u00a0") + session.connectionText(),
                theme.OVERLAY_LEVELS[logic.IN_SYNC if session.isConnected() else logic.CLOSE])))
        self._listedPeople = [person[0] for person in people[:MAX_PEOPLE]]
        rows = [
            "<tr><td>{}</td><td width=\"70\" align=\"right\">{}</td></tr>".format(
                coloured(ready + self._shorten(name), logic.usernameColour(name, True)), coloured(offset, colour, bold=True))
            for name, offset, colour, ready in people[:MAX_PEOPLE]]
        if len(people) > MAX_PEOPLE:
            rows.append("<tr><td colspan=\"2\">{}</td></tr>".format(coloured("+{}".format(len(people) - MAX_PEOPLE), "#e6e6e6")))
        self.people.setText("<table width=\"100%\">{}</table>".format("".join(rows)))
        self.people.setVisible(session.isConnected() and bool(people))
        self.message.setText(coloured(message, theme.TEXT_ON_VIDEO))
        self.message.setVisible(bool(message))

    @staticmethod
    def _shorten(name, length=22):
        return name if len(name) <= length else name[:length - 1] + "\u2026"

    def _updateChat(self, always):
        oldest = 0 if always else time.time() - CHAT_AGE
        entries = [entry for entry in list(self.session.history())[-CHAT_LINES:] if time.mktime(entry.time) >= oldest]
        if always and not entries:
            entries = [getMessage("room-chat-empty")]
        if entries == self._shownChat:
            return
        self._shownChat = entries
        self.lines.setText("<br>".join(
            coloured(entry, "#e6e6e6") if isinstance(entry, str) else
            coloured(entry.username, logic.usernameColour(entry.username, True), bold=True) + " " +
            coloured(entry.text, theme.TEXT_ON_VIDEO) if entry.kind is None else
            "<i>{}</i>".format(coloured(entry.text, "#e6e6e6")) for entry in entries))

    def _place(self, screen, opacity, showInput):
        x, y, width, height = screen
        above = below = None
        for surface, shown in (
                (self.status, True), (self.actions, self.session.needsReconnecting()),
                (self.entry, showInput), (self.chat, bool(self._shownChat)), (self.shortcuts, "toggleShortcuts" in self._shortcuts)):
            if not shown:
                if surface.isVisible():
                    surface.hide()
                continue
            scale = surface.devicePixelRatioF()
            margin = int(MARGIN * scale)
            surfaceWidth, surfaceHeight = (int(size * scale + 0.99) for size in surface.sizeFor(
                min(surface.preferredWidth, int((width - 2 * margin) / scale))))
            if surface is self.shortcuts:
                left, top = x + margin, y + margin
            elif surface in (self.status, self.actions):
                left = x + width - surfaceWidth - margin
                top = (y + margin) if above is None else above
                above = top + surfaceHeight + margin // 3
            else:
                left = x + margin
                # Above the controls of a player in fullscreen, and the taskbar
                bottom = (y + height - margin * 4) if below is None else below
                top = bottom - surfaceHeight
                below = top - margin // 3
            if surface.windowOpacity() != opacity:
                surface.setWindowOpacity(opacity)
            hwnd = int(surface.winId())
            if not surface.isVisible():
                surface.show()
            winapi.placeAbove(hwnd, self.playerWindow, left, top, surfaceWidth, surfaceHeight, self._handles)

    def stop(self):
        self._fadeTimer.stop()
        self._removeHooks()
        if self._menu:
            self._menu.close()
        QtWidgets.QApplication.instance().focusWindowChanged.disconnect(self._focusChanged)
        self.visibility.setEnabled(False, 0)
        self.visibility.stayWhile("typing", False, 0)  # A check whether it still has the focus may be on its way
        for surface in self.surfaces:
            surface.close()
            surface.deleteLater()
