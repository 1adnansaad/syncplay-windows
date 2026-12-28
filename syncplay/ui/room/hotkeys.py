"""System-wide keyboard shortcuts, by default only while the player or Syncplay is in front."""
import os
from ctypes import wintypes

from syncplay.ui.room import logic, winapi
from syncplay.vendor.Qt import QtCore, QtWidgets


class Hotkeys(QtWidgets.QWidget):
    """Never shown. It exists because Windows sends hotkeys to a window."""
    pressed = QtCore.Signal(str)
    conflictsChanged = QtCore.Signal()

    def __init__(self):
        super(Hotkeys, self).__init__()
        self.conflicts = set()  # Actions whose hotkey belongs to another program
        self.suspended = False  # While choosing hotkeys, which would otherwise not reach the input
        self._hotkeys = {}
        self._everywhere = False
        self._playerProcesses = set()
        self._registered = {}  # Id to action
        self._hwnd = int(self.winId())
        self._hook = winapi.WinEventHook(lambda *_: self.refresh(), winapi.EVENT_SYSTEM_FOREGROUND)
        QtWidgets.QApplication.instance().applicationStateChanged.connect(self.refresh)

    def configure(self, enabled, everywhere, hotkeys):
        self._unregister()
        self._everywhere = everywhere
        duplicates = logic.duplicateHotkeys(hotkeys)
        self._hotkeys = {
            action: logic.parseHotkey(text) for action, text in hotkeys.items()
            if enabled and logic.parseHotkey(text) and action not in duplicates}
        self.refresh()

    def working(self):
        return [action for action in self._hotkeys if action not in self.conflicts]

    def setPlayerProcesses(self, processes):
        self._playerProcesses = processes
        self.refresh()

    def setSuspended(self, suspended):
        self.suspended = suspended
        self.refresh()

    def refresh(self, *_):
        foreground = winapi.windowProcess(winapi.foregroundWindow())
        wanted = bool(self._hotkeys) and not self.suspended and (
            self._everywhere or foreground == os.getpid() or foreground in self._playerProcesses)
        if wanted and not self._registered:
            self._register()
        elif not wanted and self._registered:
            self._unregister()

    def _register(self):
        conflicts = set()
        for number, (action, (modifiers, key)) in enumerate(self._hotkeys.items(), 1):
            if winapi.user32.RegisterHotKey(self._hwnd, number, modifiers | winapi.MOD_NOREPEAT, key):
                self._registered[number] = action
            else:
                conflicts.add(action)
        if conflicts != self.conflicts:
            self.conflicts = conflicts
            self.conflictsChanged.emit()

    def _unregister(self):
        for number in self._registered:
            winapi.user32.UnregisterHotKey(self._hwnd, number)
        self._registered = {}

    def isTaken(self, text):
        """Whether another program has this hotkey. Only for hotkeys which are not registered right now."""
        modifiers, key = logic.parseHotkey(text)
        if winapi.user32.RegisterHotKey(self._hwnd, 0xBFF0, modifiers, key):
            winapi.user32.UnregisterHotKey(self._hwnd, 0xBFF0)
            return False
        return True

    def nativeEvent(self, eventType, message):
        if bytes(eventType) == b"windows_generic_MSG":
            details = wintypes.MSG.from_address(int(message))
            if details.message == winapi.WM_HOTKEY and details.wParam in self._registered:
                # Not from here, as this is in the middle of Qt handling a message
                action = self._registered[details.wParam]
                if self._hotkeys[action][0] & winapi.MOD_ALT:
                    winapi.keepMenuClosed()
                QtCore.QTimer.singleShot(0, lambda: self.pressed.emit(action))
                return True, 0
        return False, 0

    def stop(self):
        self._hotkeys = {}
        self._unregister()
        self._hook.remove()
        QtWidgets.QApplication.instance().applicationStateChanged.disconnect(self.refresh)
