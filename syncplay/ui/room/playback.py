from syncplay.messages import getMessage
from syncplay.ui.room import logic, theme
from syncplay.vendor.Qt import QtCore, QtWidgets
from syncplay.vendor.Qt.QtCore import Qt


class PlaybackPanel(QtWidgets.QWidget):
    """Controls for the player. Everything goes through the client, so that it reaches the room as usual."""
    def __init__(self, session):
        super(PlaybackPanel, self).__init__()
        self.session = session
        self.title = theme.label(style="subtle")
        self.title.setMinimumWidth(40)
        self.title.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.previous = theme.glyphButton("previous", getMessage("room-previous"))
        self.play = theme.glyphButton("play", getMessage("room-play"))
        self.next = theme.glyphButton("next", getMessage("room-next"))
        self.elapsed = theme.label("00:00")
        self.total = theme.label("00:00")
        self.slider = QtWidgets.QSlider(Qt.Horizontal)
        theme.describe(self.slider, getMessage("room-seek"))
        self.volumeIcon = theme.label(theme.ICONS["volume"])
        self.volumeIcon.setFont(theme.iconFont(14))
        self.volumeIcon.setStyleSheet("font-family: {};".format(theme.ICON_FONT))
        self.volume = QtWidgets.QSlider(Qt.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setFixedWidth(80)
        theme.describe(self.volume, getMessage("room-volume"))
        self.launch = QtWidgets.QPushButton()
        self.launch.setObjectName("primary")
        self.launch.clicked.connect(lambda: self.session.client.launchPlayer())
        self.controls = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(self.controls)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        for widget in (self.previous, self.play, self.next, self.elapsed):
            row.addWidget(widget)
        row.addWidget(self.slider, 1)
        for widget in (self.total, self.volumeIcon, self.volume):
            row.addWidget(widget)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(4)
        layout.addWidget(self.title)
        layout.addWidget(self.controls)
        layout.addWidget(self.launch)
        self.previous.clicked.connect(lambda: self._changeIndex(-1))
        self.next.clicked.connect(lambda: self._changeIndex(1))
        self.play.clicked.connect(self._togglePause)
        self._seekTimer = QtCore.QTimer(self)  # Keyboard and wheel make many small steps
        self._seekTimer.setSingleShot(True)
        self._seekTimer.setInterval(250)
        self._seekTimer.timeout.connect(self._seek)
        self.slider.sliderReleased.connect(self._seek)
        self.slider.actionTriggered.connect(lambda _: None if self.slider.isSliderDown() else self._seekTimer.start())
        self.slider.sliderMoved.connect(lambda position: self.elapsed.setText(logic.formatDuration(position)))
        self.volume.valueChanged.connect(lambda value: self.session.client._player.setVolume(value))
        session.ticked.connect(self.refresh)
        session.changed.connect(self.refresh)
        self.refresh()

    def _togglePause(self):
        self.session.client.setPaused(not self.session.isPaused())
        self.refresh()

    def _seek(self):
        self._seekTimer.stop()
        self.session.client.setPosition(float(self.slider.sliderPosition()))

    def _nextIndex(self, step):
        """Position in the shared playlist to go to, or None."""
        client = self.session.client
        if not client or not self.session.isConnected() or not client.sharedPlaylistIsEnabled():
            return None
        index = client.playlist._playlistIndex
        count = len(client.playlist._playlist or [])
        if index is None:
            return 0 if count and step > 0 else None
        if step > 0 and index + 1 >= count:
            return 0 if count > 1 and client.isPlaylistLoopingEnabled() else None
        return index + step if index + step >= 0 else None

    def _changeIndex(self, step):
        index = self._nextIndex(step)
        if index is not None:
            self.session.client.changeToPlaylistIndex(index, resetPosition=True)

    def refresh(self):
        session = self.session
        hasPlayer = not session.client or not session.client.playerIsNotReady()
        self.controls.setVisible(hasPlayer)
        self.launch.setVisible(not hasPlayer)
        if not hasPlayer:
            isClosed, name = session.client.playerIsClosed, session.playerName()
            self.title.setText(getMessage("room-player-closed").format(name) if isClosed else "")
            self.launch.setText(getMessage("room-launch-player" if isClosed else "room-player-starting").format(name))
            self.launch.setEnabled(isClosed)
            return
        hasFile = session.hasFile()
        holding = bool(session.client) and session.client.isHoldingLocalFile()
        paused = not hasFile or session.isPaused()
        controllable = session.canControl()
        file_ = session.client.userlist.currentUser.file if hasFile else None
        self.title.setText(
            getMessage("room-nothing-loaded") if not hasFile else getMessage("room-holding") if holding
            else session.localFileName())
        self.play.setText(theme.ICONS["play" if paused else "pause"])
        theme.describe(
            self.play, getMessage("room-play" if paused else "room-pause"),
            None if controllable or holding else getMessage("room-operators-only"))
        self.play.setEnabled(hasFile and (controllable or holding))
        self.slider.setEnabled(hasFile and controllable)
        self.previous.setEnabled(controllable and self._nextIndex(-1) is not None)
        self.next.setEnabled(controllable and self._nextIndex(1) is not None)
        duration = int(file_["duration"] or 0) if file_ else 0
        self.slider.setMaximum(max(duration, 0))
        self.total.setText(logic.formatDuration(duration) if duration > 0 else "\u2013")
        if not self.slider.isSliderDown() and not self._seekTimer.isActive():
            position = session.client.getPlayerPosition() if hasFile else 0
            self.slider.setValue(int(position))
            self.elapsed.setText(logic.formatDuration(position))
        volume = session.client._player.getVolume() if session.volumeSupported() else None
        self.volume.setVisible(volume is not None)
        self.volumeIcon.setVisible(volume is not None)
        if volume is not None and not self.volume.isSliderDown():
            self.volume.blockSignals(True)
            self.volume.setValue(volume)
            self.volume.blockSignals(False)
