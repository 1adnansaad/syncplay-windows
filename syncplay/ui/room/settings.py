"""Settings which can be changed while in a room."""
from syncplay.messages import getMessage
from syncplay.ui.room import logic, theme
from syncplay.vendor.Qt import QtCore, QtWidgets
from syncplay.vendor.Qt.QtCore import Qt

CHECKBOXES = {
    "overlayEnabled": "room-settings-overlay-enabled",
    "pauseOnDisconnect": "room-settings-pause-on-disconnect",
    "sharePlaybackPosition": "room-settings-share-position",
    "hotkeysEnabled": "room-settings-hotkeys-enabled",
    "hotkeysEverywhere": "room-settings-hotkeys-everywhere",
}
MODIFIER_KEYS = (Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta, Qt.Key_AltGr)


class HotkeyEdit(QtWidgets.QLineEdit):
    """Shows the keys pressed while it has focus. Tab on its own still moves on to the next field."""
    changed = QtCore.Signal()

    def __init__(self, text):
        super(HotkeyEdit, self).__init__(text)
        self.setReadOnly(True)
        self.setMinimumWidth(140)

    def event(self, event):
        if event.type() == QtCore.QEvent.KeyPress and event.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier) \
                and event.key() not in MODIFIER_KEYS:
            modifiers = sum(logic.MODIFIERS[name] for name, modifier in (
                ("Ctrl", Qt.ControlModifier), ("Shift", Qt.ShiftModifier), ("Alt", Qt.AltModifier), ("Meta", Qt.MetaModifier))
                if event.modifiers() & modifier)
            text = logic.hotkeyText(modifiers, event.nativeVirtualKey())
            if text:
                self.setText(text)
                self.changed.emit()
            return True
        if event.type() == QtCore.QEvent.KeyPress and event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.setText("")
            self.changed.emit()
            return True
        return super(HotkeyEdit, self).event(event)


class RoomSettings(QtWidgets.QDialog):
    def __init__(self, parent, config, isTaken):
        super(RoomSettings, self).__init__(parent)
        self._isTaken = isTaken
        self.setWindowTitle(getMessage("room-settings"))
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self.checkboxes = {}
        for option, text in CHECKBOXES.items():
            self.checkboxes[option] = QtWidgets.QCheckBox(getMessage(text))
            self.checkboxes[option].setChecked(bool(config[option]))
        self.times = {}
        for option in ("overlayHoldTime", "overlayFadeSeconds"):
            box = QtWidgets.QDoubleSpinBox()
            box.setRange(0, 60)
            box.setDecimals(1)
            box.setSingleStep(0.5)
            box.setSuffix(getMessage("room-settings-seconds"))
            box.setValue(config[option])
            self.times[option] = box
        self.hotkeys, self._problems = {}, {}
        for action, text in logic.effectiveHotkeys(config["hotkeys"]).items():
            edit = HotkeyEdit(text)
            edit.setAccessibleName(getMessage("room-hotkey-" + action))
            edit.changed.connect(self._check)
            self.hotkeys[action] = edit
            self._problems[action] = theme.label(style="errorText")

        content = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(content)
        self._heading(layout, "room-settings-overlay")
        layout.addWidget(self.checkboxes["overlayEnabled"])
        form = QtWidgets.QFormLayout()
        form.addRow(getMessage("room-settings-hold"), self.times["overlayHoldTime"])
        form.addRow(getMessage("room-settings-fade"), self.times["overlayFadeSeconds"])
        layout.addLayout(form)
        self._heading(layout, "room-settings-recovery")
        layout.addWidget(self.checkboxes["pauseOnDisconnect"])
        layout.addWidget(self.checkboxes["sharePlaybackPosition"])
        self._heading(layout, "room-settings-hotkeys")
        layout.addWidget(self.checkboxes["hotkeysEnabled"])
        layout.addWidget(self.checkboxes["hotkeysEverywhere"])
        grid = QtWidgets.QGridLayout()
        for row, (action, edit) in enumerate(self.hotkeys.items()):
            clear = theme.glyphButton("clear", "{}: {}".format(getMessage("room-hotkey-" + action), getMessage("room-settings-hotkey-clear")))
            clear.setToolTip(getMessage("room-settings-hotkey-clear"))
            clear.clicked.connect(lambda _=False, edit=edit: (edit.clear(), self._check()))
            label = theme.label(getMessage("room-hotkey-" + action))
            label.setBuddy(edit)
            for column, widget in enumerate((label, edit, clear, self._problems[action])):
                grid.addWidget(widget, row, column)
        grid.setColumnStretch(3, 1)
        layout.addLayout(grid)
        hint = theme.label(getMessage("room-settings-hotkeys-hint"), "subtle")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        reset = QtWidgets.QPushButton(getMessage("room-settings-hotkey-reset"))
        reset.clicked.connect(self._reset)
        layout.addWidget(reset, 0, Qt.AlignLeft)
        layout.addStretch(1)
        scroll = QtWidgets.QScrollArea()  # For small screens
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setWidget(content)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        self._okButton = buttons.button(QtWidgets.QDialogButtonBox.Ok)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer = QtWidgets.QVBoxLayout(self)
        outer.addWidget(scroll, 1)
        outer.addWidget(buttons)
        self.resize(560, 620)
        self._check()

    @staticmethod
    def _heading(layout, text):
        layout.addSpacing(6)
        layout.addWidget(theme.label(getMessage(text), "heading"))

    def _reset(self):
        for action, edit in self.hotkeys.items():
            edit.setText(logic.DEFAULT_HOTKEYS[action])
        self._check()

    def _texts(self):
        return {action: edit.text() for action, edit in self.hotkeys.items()}

    def _check(self):
        texts = self._texts()
        duplicates = logic.duplicateHotkeys(texts)
        for action, text in texts.items():
            self._problems[action].setText(
                getMessage("room-hotkey-duplicate") if action in duplicates else
                getMessage("room-hotkey-conflict") if text and self._isTaken(text) else "")
        self._okButton.setEnabled(not duplicates)

    def changes(self, config):
        """What is different from the current settings."""
        values = {option: box.isChecked() for option, box in self.checkboxes.items()}
        values.update({option: box.value() for option, box in self.times.items()})
        values["hotkeys"] = {
            action: text for action, text in self._texts().items() if text != logic.DEFAULT_HOTKEYS[action]}
        return {option: value for option, value in values.items() if value != config[option]}
