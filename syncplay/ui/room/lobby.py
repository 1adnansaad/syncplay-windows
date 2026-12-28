"""Who is in the room, and the readiness of the local user."""
import time

from syncplay import utils
from syncplay.messages import getMessage
from syncplay.ui.room import logic, theme, winapi
from syncplay.vendor.Qt import QtCore, QtGui, QtWidgets
from syncplay.vendor.Qt.QtCore import Qt

PERSON_ROLE = Qt.UserRole + 1
ROW_HEIGHT = 46


def readinessText(person):
    if person.file is None:
        return getMessage("room-user-no-file")
    if person.ready is None:
        return getMessage("room-user-readiness-unknown")
    return getMessage("room-user-ready" if person.ready else "room-user-not-ready")


def differencesText(differences):
    return getMessage("room-file-different").format(
        ", ".join(getMessage("file-difference-" + difference) for difference in differences))


def matchText(person):
    if person.isSelf or person.file is None:
        return ""
    if person.match == logic.MISMATCH:
        return differencesText(person.differences)
    return getMessage("room-file-same" if person.match == logic.MATCH else "room-file-unknown")


class PersonDelegate(QtWidgets.QStyledItemDelegate):
    def __init__(self, view):
        super(PersonDelegate, self).__init__(view)
        # Started by drawing text which scrolls, so it stops by itself if there is none or nobody can see it
        self._scrollTimer = QtCore.QTimer(self)
        self._scrollTimer.setSingleShot(True)
        self._scrollTimer.timeout.connect(view.viewport().update)

    def _scroll(self, distance):
        position, change = logic.scrollPosition(time.monotonic(), distance)
        delay = int(change * 1000) + 1
        if not self._scrollTimer.isActive() or self._scrollTimer.remainingTime() > delay:
            self._scrollTimer.start(delay)
        return position

    def sizeHint(self, option, index):
        return QtCore.QSize(120, ROW_HEIGHT)

    def paint(self, painter, option, index):
        person = index.data(PERSON_ROLE)
        rect = option.rect.adjusted(8, 4, -8, -4)
        painter.save()
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        if option.state & (QtWidgets.QStyle.State_Selected | QtWidgets.QStyle.State_MouseOver):
            painter.setPen(Qt.NoPen)
            painter.setBrush(QtGui.QColor(theme.HOVER))
            painter.drawRoundedRect(option.rect.adjusted(2, 1, -2, -1), 6, 6)
        font, bold = QtGui.QFont(option.font), QtGui.QFont(option.font)
        bold.setWeight(QtGui.QFont.DemiBold)
        lineHeight = rect.height() // 2

        def draw(text, colour, usedFont, line, alignment=Qt.AlignLeft, reserved=0, scrolls=False):
            metrics = QtGui.QFontMetrics(usedFont)
            painter.setFont(usedFont)
            painter.setPen(QtGui.QColor(colour))
            area = QtCore.QRect(rect.left(), rect.top() + line * lineHeight, rect.width() - reserved, lineHeight)
            width = metrics.horizontalAdvance(text)
            if scrolls and width > area.width() > 0 and winapi.showsAnimations():
                painter.setClipRect(area, Qt.IntersectClip)
                area.setLeft(area.left() - self._scroll(width - area.width()))
                painter.drawText(area, alignment | Qt.AlignVCenter | Qt.TextDontClip, text)
            else:
                painter.drawText(area, alignment | Qt.AlignVCenter, metrics.elidedText(text, Qt.ElideRight, area.width()))
            return width + 12

        # Right-hand side first, as it is short and must not be cut off
        used = 0
        if not person.isSelf:
            level = theme.LEVELS[logic.offsetLevel(person.offset)]
            used = draw(logic.formatOffset(person.offset), level, bold, 0, Qt.AlignRight)
        ready = person.file is not None and person.ready
        usedBelow = draw(
            ("\u2713 " if ready else "") + readinessText(person), theme.LEVELS[logic.IN_SYNC] if ready else theme.SUBTLE,
            font, 1, Qt.AlignRight)
        notes = [getMessage("room-you")] if person.isSelf else []
        notes += [getMessage("room-operator")] if person.isOperator else []
        name = person.name + (" ({})".format(", ".join(notes)) if notes else "")
        draw(name, logic.usernameColour(person.name, theme.DARK), bold, 0, reserved=used)
        details = [text for text in (matchText(person), person.file["name"] if person.file else "") if text]
        draw(
            " \u00b7 ".join(details), theme.LEVELS[logic.APART] if person.match == logic.MISMATCH and not person.isSelf else theme.SUBTLE,
            font, 1, reserved=usedBelow, scrolls=True)  # Last, as this limits where can be drawn
        painter.restore()


class LobbyPanel(QtWidgets.QWidget):
    selectMedia = QtCore.Signal()
    personMenuRequested = QtCore.Signal(str, QtCore.QPoint)
    personActivated = QtCore.Signal(str)

    def __init__(self, session, autoplayFrame):
        super(LobbyPanel, self).__init__()
        self.session = session
        self._shown = None
        self.readyCount = theme.label(style="subtle")
        self.roomOffset = theme.label(style="subtle")
        heading = QtWidgets.QHBoxLayout()
        heading.addWidget(theme.label(getMessage("room-people"), "heading"))
        heading.addWidget(self.readyCount)
        heading.addStretch(1)
        heading.addWidget(self.roomOffset)
        self.people = QtWidgets.QListWidget()
        self.people.setItemDelegate(PersonDelegate(self.people))
        self.people.setAccessibleName(getMessage("room-people"))
        self.people.setMouseTracking(True)
        self.people.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.people.setMinimumHeight(ROW_HEIGHT + 8)
        self.people.setContextMenuPolicy(Qt.CustomContextMenu)
        self.people.customContextMenuRequested.connect(self._menuRequested)
        self.people.itemActivated.connect(lambda item: self.personActivated.emit(item.data(PERSON_ROLE).name))
        self.countdown = theme.label(style="heading")
        self.cancelButton = QtWidgets.QPushButton(getMessage("room-cancel"))
        self.cancelButton.clicked.connect(lambda: session.client.cancelAutoplayCountdown())
        self.countdownRow = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(self.countdownRow)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.countdown, 1)
        row.addWidget(self.cancelButton)
        self.readyButton = QtWidgets.QPushButton()
        self.readyButton.setObjectName("primary")
        self.readyButton.clicked.connect(self._readyClicked)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.addLayout(heading)
        layout.addWidget(self.people, 1)
        layout.addWidget(self.countdownRow)
        layout.addWidget(self.readyButton)
        layout.addWidget(autoplayFrame)
        session.changed.connect(self.refresh)
        session.ticked.connect(self.refresh)
        session.countdownChanged.connect(self.refresh)
        self.refresh()

    def _readyClicked(self):
        if self.session.readyState() == logic.READY_SELECT_MEDIA:
            self.selectMedia.emit()
        else:
            self.session.toggleReady()

    def _menuRequested(self, position):
        item = self.people.itemAt(position)
        if item:
            self.personMenuRequested.emit(item.data(PERSON_ROLE).name, self.people.viewport().mapToGlobal(position))

    def refresh(self):
        people = self.session.participants()
        connected = self.session.isConnected()
        state = self.session.readyState()
        roomOffset = self.session.client.getOffsetFromRoom() if self.session.client else None
        shown = (
            [person._replace(offset=logic.formatOffset(person.offset)) for person in people],
            [logic.offsetLevel(person.offset) for person in people],
            connected, state, self.session.countdown, logic.formatOffset(roomOffset), self.session.supports("userPositions"))
        if shown == self._shown:
            return
        self._shown = shown
        self._showPeople(people)
        withFile = [person for person in people if person.file is not None or person.isSelf]
        self.readyCount.setText(
            getMessage("room-ready-count").format(sum(bool(person.ready) for person in withFile), len(people))
            if connected and self.session.supports("readiness") else "")
        # Without support by the server, this is the only position which can be compared
        self.roomOffset.setText(getMessage("room-offset-room").format(logic.formatOffset(roomOffset)))
        self.roomOffset.setVisible(connected and not self.session.supports("userPositions") and roomOffset is not None)
        self.roomOffset.setToolTip(getMessage("room-offset-no-server-support"))
        self.countdownRow.setVisible(self.session.countdown is not None)
        self.countdown.setText(getMessage("room-countdown").format(self.session.countdown))
        self._showReadyButton(state)

    def _showReadyButton(self, state):
        self.readyButton.setText({
            logic.READY_RECONNECTING: getMessage("room-reconnecting"),
            logic.READY_UNSUPPORTED: getMessage("room-ready-unsupported"),
            logic.READY_SELECT_MEDIA: getMessage("room-ready-select-media"),
            logic.READY_OFF: getMessage("room-ready"),
            logic.READY_ON: getMessage("room-ready-cancel")}[state])
        self.readyButton.setEnabled(state not in (logic.READY_RECONNECTING, logic.READY_UNSUPPORTED))
        if self.readyButton.property("state") != state:
            self.readyButton.setProperty("state", state)
            self.readyButton.style().unpolish(self.readyButton)
            self.readyButton.style().polish(self.readyButton)

    def _showPeople(self, people):
        while self.people.count() > len(people):
            self.people.takeItem(self.people.count() - 1)
        while self.people.count() < len(people):
            self.people.addItem(QtWidgets.QListWidgetItem())
        for row, person in enumerate(people):
            item = self.people.item(row)
            item.setData(PERSON_ROLE, person)
            offset = "" if person.isSelf else \
                logic.formatOffset(person.offset) if person.offset is not None else getMessage("room-offset-unavailable")
            description = [person.name, readinessText(person), matchText(person), offset]
            if person.file:
                description.append("{} ({}, {})".format(
                    person.file["name"], utils.formatTime(person.file["duration"] or 0), utils.formatSize(person.file["size"])))
            item.setData(Qt.AccessibleTextRole, ", ".join(text for text in description if text))
            item.setToolTip("\n".join([text for text in description if text] + (
                [] if person.isSelf else [getMessage("room-offset-tooltip" if person.offset is not None else (
                    "room-offset-unavailable" if self.session.supports("userPositions") else "room-offset-no-server-support"))])))
