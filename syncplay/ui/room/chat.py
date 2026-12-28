import time

from syncplay import constants
from syncplay.messages import getMessage
from syncplay.ui.room import logic, theme
from syncplay.vendor.Qt import QtCore, QtGui, QtWidgets


class ChatPanel(QtWidgets.QWidget):
    """History of the current room above the given input and send button, which belong to the window."""
    unreadChanged = QtCore.Signal(int)

    def __init__(self, session, chatInput, chatButton):
        super(ChatPanel, self).__init__()
        self.session = session
        self.unread = 0
        self.input = chatInput
        self.button = chatButton
        self.view = QtWidgets.QTextBrowser()
        self.view.setOpenLinks(False)
        self.view.setAccessibleName(getMessage("room-chat-history"))
        self.view.document().setMaximumBlockCount(500)
        self.input.setAccessibleName(getMessage("room-chat-placeholder"))
        self.button.setIcon(QtGui.QIcon())
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.input, 1)
        row.addWidget(self.button)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 8)
        layout.addWidget(self.view, 1)
        layout.addLayout(row)
        session.entryAdded.connect(self._entryAdded)
        session.historyReplaced.connect(self._showHistory)
        session.changed.connect(self._updateInput)
        self._updateInput()

    def _updateInput(self):
        offline = not self.session.isConnected()
        self.button.setEnabled(self.session.canChat())
        self.input.setReadOnly(not self.session.canChat())  # Not disabled, so that a draft survives an outage
        self.input.setPlaceholderText(getMessage(
            "room-chat-offline" if offline else "room-chat-placeholder" if self.session.canChat() else "room-chat-disabled"))

    def _isRead(self):
        return self.view.isVisible() and self.window().isActiveWindow()

    def _entryAdded(self, entry):
        scrollBar = self.view.verticalScrollBar()
        atEnd = scrollBar.value() >= scrollBar.maximum() - 4
        self._append(entry)
        if atEnd:
            scrollBar.setValue(scrollBar.maximum())
        if entry.kind is None and entry.username != self.session.client.getUsername() and not self._isRead():
            self._setUnread(self.unread + 1)

    def _setUnread(self, unread):
        if unread != self.unread:
            self.unread = unread
            self.unreadChanged.emit(unread)

    def markRead(self):
        if self._isRead():
            self._setUnread(0)

    def showEvent(self, event):
        super(ChatPanel, self).showEvent(event)
        QtCore.QTimer.singleShot(0, self.markRead)

    def _showHistory(self):
        self.view.clear()
        self._setUnread(0)
        for entry in self.session.history():
            self._append(entry)
        self.view.moveCursor(QtGui.QTextCursor.End)

    def _append(self, entry):
        """Only ever inserts plain text, so nothing in a message can act as markup."""
        cursor = QtGui.QTextCursor(self.view.document())
        cursor.movePosition(QtGui.QTextCursor.End)
        if not self.view.document().isEmpty():
            cursor.insertBlock()
        cursor.insertText(time.strftime("%H:%M  ", entry.time), self._format(theme.SUBTLE))
        if entry.kind is None:
            cursor.insertText(entry.username, self._format(logic.usernameColour(entry.username, theme.DARK), bold=True))
            cursor.insertText("  " + entry.text, self._format(theme.TEXT))
        else:
            sign = {constants.NOTICE_JOIN: "\u2192 ", constants.NOTICE_LEAVE: "\u2190 "}.get(entry.kind, "")
            cursor.insertText(sign + entry.text, self._format(theme.NOTICE_COLOURS.get(entry.kind, theme.SUBTLE), italic=True))

    @staticmethod
    def _format(colour, bold=False, italic=False):
        style = QtGui.QTextCharFormat()
        style.setForeground(QtGui.QColor(colour))
        style.setFontWeight(QtGui.QFont.DemiBold if bold else QtGui.QFont.Normal)
        style.setFontItalic(italic)
        return style
