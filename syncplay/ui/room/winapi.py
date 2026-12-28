"""The parts of the Windows API used by the room window and overlay, through ctypes.

All coordinates are physical pixels. Window handles are plain ints.
"""
import ctypes
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x8
WS_EX_TOOLWINDOW = 0x80
GW_HWNDPREV = 3
GW_OWNER = 4
GA_ROOTOWNER = 3
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE = 0x1, 0x2, 0x4, 0x10
SWP_NOOWNERZORDER = 0x200
HWND_TOP, HWND_TOPMOST = 0, -1
DWMWA_CLOAKED = 14
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND = 33, 2
DWMWA_SYSTEMBACKDROP_TYPE = 38
DWMSBT_MAINWINDOW, DWMSBT_TRANSIENTWINDOW = 2, 3  # Mica and acrylic
MONITOR_DEFAULTTONEAREST = 2
WM_NCCALCSIZE, WM_NCACTIVATE = 0x83, 0x86
TH32CS_SNAPPROCESS = 0x2
WM_HOTKEY = 0x0312
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 1, 2, 4, 8, 0x4000

EVENT_SYSTEM_FOREGROUND = 0x3
EVENT_SYSTEM_MINIMIZESTART, EVENT_SYSTEM_MINIMIZEEND = 0x16, 0x17
EVENT_OBJECT_DESTROY, EVENT_OBJECT_SHOW, EVENT_OBJECT_HIDE, EVENT_OBJECT_REORDER = 0x8001, 0x8002, 0x8003, 0x8004
EVENT_OBJECT_LOCATIONCHANGE = 0x800B
WINEVENT_OUTOFCONTEXT, WINEVENT_SKIPOWNPROCESS = 0, 2

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
WINEVENTPROC = ctypes.WINFUNCTYPE(
    None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND, wintypes.LONG, wintypes.LONG, wintypes.DWORD, wintypes.DWORD)


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260)]


def _declare(function, restype, *argtypes):
    function.restype = restype
    function.argtypes = argtypes


# Without these, handles would be cut to 32 bits
_declare(user32.EnumWindows, wintypes.BOOL, WNDENUMPROC, wintypes.LPARAM)
_declare(user32.GetWindowThreadProcessId, wintypes.DWORD, wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
_declare(user32.IsWindow, wintypes.BOOL, wintypes.HWND)
_declare(user32.IsWindowVisible, wintypes.BOOL, wintypes.HWND)
_declare(user32.IsIconic, wintypes.BOOL, wintypes.HWND)
_declare(user32.GetWindow, wintypes.HWND, wintypes.HWND, wintypes.UINT)
_declare(user32.GetAncestor, wintypes.HWND, wintypes.HWND, wintypes.UINT)
_declare(user32.GetForegroundWindow, wintypes.HWND)
_declare(user32.SetForegroundWindow, wintypes.BOOL, wintypes.HWND)
_declare(user32.GetWindowLongW, wintypes.LONG, wintypes.HWND, ctypes.c_int)
_declare(user32.GetClientRect, wintypes.BOOL, wintypes.HWND, ctypes.POINTER(wintypes.RECT))
_declare(user32.ClientToScreen, wintypes.BOOL, wintypes.HWND, ctypes.POINTER(wintypes.POINT))
_declare(user32.SetWindowPos, wintypes.BOOL, wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
         ctypes.c_int, wintypes.UINT)
_declare(user32.MonitorFromWindow, wintypes.HMONITOR, wintypes.HWND, wintypes.DWORD)
_declare(user32.GetMonitorInfoW, wintypes.BOOL, wintypes.HMONITOR, ctypes.POINTER(MONITORINFO))
_declare(user32.DefWindowProcW, ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
_declare(user32.keybd_event, None, wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t)
_declare(user32.SetWinEventHook, wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE, WINEVENTPROC,
         wintypes.DWORD, wintypes.DWORD, wintypes.DWORD)
_declare(user32.UnhookWinEvent, wintypes.BOOL, wintypes.HANDLE)
_declare(user32.RegisterHotKey, wintypes.BOOL, wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
_declare(user32.UnregisterHotKey, wintypes.BOOL, wintypes.HWND, ctypes.c_int)
_declare(kernel32.CreateToolhelp32Snapshot, wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD)
_declare(kernel32.Process32FirstW, wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W))
_declare(kernel32.Process32NextW, wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W))
_declare(kernel32.CloseHandle, wintypes.BOOL, wintypes.HANDLE)
_declare(dwmapi.DwmGetWindowAttribute, ctypes.c_long, wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
_declare(dwmapi.DwmSetWindowAttribute, ctypes.c_long, wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)


def processTree(pid):
    """The process and its descendants. Some players are started through a small launcher."""
    children = {}
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    entry = PROCESSENTRY32W()
    entry.dwSize = ctypes.sizeof(entry)
    more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
    while more:
        children.setdefault(entry.th32ParentProcessID, []).append(entry.th32ProcessID)
        more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    kernel32.CloseHandle(snapshot)
    found, queue = set(), [pid]
    while queue:
        current = queue.pop()
        if current not in found:
            found.add(current)
            queue.extend(children.get(current, []))
    return found


def windowProcess(hwnd):
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def clientRect(hwnd):
    """(x, y, width, height) of the inside of the window on the screen."""
    rect, origin = wintypes.RECT(), wintypes.POINT(0, 0)
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)) or not user32.ClientToScreen(hwnd, ctypes.byref(origin)):
        return None
    return origin.x, origin.y, rect.right, rect.bottom


def monitorRect(hwnd):
    """(x, y, width, height) of the whole screen which shows most of the window."""
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(info)
    if not user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST), ctypes.byref(info)):
        return None
    rect = info.rcMonitor
    return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top


def isFullscreen(hwnd):
    return clientRect(hwnd) == monitorRect(hwnd)


def isCloaked(hwnd):
    """Whether the window is hidden by Windows, e.g. because it is on another virtual desktop."""
    cloaked = wintypes.DWORD()
    dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    return bool(cloaked.value)


def isShown(hwnd):
    return bool(user32.IsWindowVisible(hwnd)) and not user32.IsIconic(hwnd) and not isCloaked(hwnd)


def findPlayerWindow(pids):
    """The largest visible window of these processes. A video in fullscreen may have a window of its own."""
    best, bestArea = None, 0

    def check(hwnd, _):
        nonlocal best, bestArea
        if user32.IsWindowVisible(hwnd) and windowProcess(hwnd) in pids and not user32.GetWindow(hwnd, GW_OWNER) \
                and not user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW and not isCloaked(hwnd):
            rect = clientRect(hwnd)
            area = rect[2] * rect[3] if rect else 0
            if area > bestArea:
                best, bestArea = hwnd, area
        return True

    user32.EnumWindows(WNDENUMPROC(check), 0)
    return best


def placeAbove(hwnd, target, x, y, width, height, others=()):
    """Move a window directly above another one, so that it is covered by whatever covers that one."""
    above = user32.GetWindow(target, GW_HWNDPREV)
    while above and above != hwnd and (above in others or not user32.IsWindowVisible(above)):
        above = user32.GetWindow(above, GW_HWNDPREV)
    flags = SWP_NOACTIVATE | SWP_NOOWNERZORDER
    if above == hwnd:
        flags |= SWP_NOZORDER
    elif not above:
        above = HWND_TOPMOST if user32.GetWindowLongW(target, GWL_EXSTYLE) & WS_EX_TOPMOST else HWND_TOP
    user32.SetWindowPos(hwnd, above, x, y, width, height, flags)


def foregroundWindow():
    return user32.GetForegroundWindow()


def activate(hwnd):
    return bool(user32.SetForegroundWindow(hwnd))


def lookActive(hwnd):
    """Windows only draws acrylic behind windows which look active, but the overlay must not take the focus."""
    return user32.DefWindowProcW(hwnd, WM_NCACTIVATE, 1, 0)


def keepMenuClosed():
    """Without another key in between, letting go of Alt after a hotkey would open the menu of the program in front."""
    for flags in 0, 2:  # Press and release a key which does not mean anything
        user32.keybd_event(0xE8, 0, flags, 0)


class WinEventHook(object):
    """Calls back on the thread which created it, for as long as that thread handles messages."""
    def __init__(self, callback, first, last=None, pid=0):
        self._proc = WINEVENTPROC(lambda hook, event, hwnd, idObject, idChild, thread, time: callback(event, hwnd, idObject))
        self._handle = user32.SetWinEventHook(
            first, last or first, None, self._proc, pid, 0, WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS)

    def remove(self):
        if self._handle:
            user32.UnhookWinEvent(self._handle)
            self._handle = None


def setWindowAttribute(hwnd, attribute, value):
    data = ctypes.c_int(value)
    return dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(data), ctypes.sizeof(data)) == 0


class MARGINS(ctypes.Structure):
    _fields_ = [("left", ctypes.c_int), ("right", ctypes.c_int), ("top", ctypes.c_int), ("bottom", ctypes.c_int)]


class HIGHCONTRASTW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwFlags", wintypes.DWORD), ("lpszDefaultScheme", ctypes.c_void_p)]


_declare(dwmapi.DwmExtendFrameIntoClientArea, ctypes.c_long, wintypes.HWND, ctypes.POINTER(MARGINS))
_declare(user32.SystemParametersInfoW, wintypes.BOOL, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT)


def extendFrame(hwnd):
    dwmapi.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(MARGINS(-1, -1, -1, -1)))


def isHighContrast():
    data = HIGHCONTRASTW(ctypes.sizeof(HIGHCONTRASTW), 0, None)
    user32.SystemParametersInfoW(0x42, data.cbSize, ctypes.byref(data), 0)  # SPI_GETHIGHCONTRAST
    return bool(data.dwFlags & 1)


def showsAnimations():
    """Whether "Animation effects" are on in the accessibility settings of Windows."""
    enabled = wintypes.BOOL(True)
    user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)  # SPI_GETCLIENTAREAANIMATION
    return bool(enabled.value)


def updateFrame(hwnd):
    """Makes Windows ask again how much of the window is frame."""
    user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE | 0x20)


def drives():
    mask = kernel32.GetLogicalDrives()
    return ["{}:\\".format(chr(65 + index)) for index in range(26) if mask >> index & 1]
