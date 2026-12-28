"""Thumbnails and durations from the Windows shell, which uses the codecs and caches of the system.

Everything here can be slow, so it belongs in a worker thread.
"""
import ctypes
import queue
import threading
from ctypes import wintypes

from syncplay.vendor.Qt import QtGui
from syncplay.vendor.Qt.QtCore import Qt

ole32 = ctypes.WinDLL("ole32")
shell32 = ctypes.WinDLL("shell32")
gdi32 = ctypes.WinDLL("gdi32")
user32 = ctypes.WinDLL("user32")


class GUID(ctypes.Structure):
    _fields_ = [("data1", wintypes.DWORD), ("data2", wintypes.WORD), ("data3", wintypes.WORD), ("data4", ctypes.c_ubyte * 8)]

    def __init__(self, text):
        super(GUID, self).__init__()
        ole32.CLSIDFromString(ctypes.c_wchar_p(text), ctypes.byref(self))


class PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", GUID), ("pid", wintypes.DWORD)]


class BITMAP(ctypes.Structure):
    _fields_ = [
        ("bmType", wintypes.LONG), ("bmWidth", wintypes.LONG), ("bmHeight", wintypes.LONG), ("bmWidthBytes", wintypes.LONG),
        ("bmPlanes", wintypes.WORD), ("bmBitsPixel", wintypes.WORD), ("bmBits", ctypes.c_void_p)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD)]


IID_IShellItem2 = GUID("{7e9fb0d3-919f-4307-ab2e-9b1860310c93}")
IID_IShellItemImageFactory = GUID("{bcc18b79-ba16-442f-80c4-8a59c30c463b}")
PKEY_Media_Duration = PROPERTYKEY(GUID("{64440490-4c8b-11d1-8b70-080036b11a03}"), 3)
RELEASE, GET_IMAGE, GET_UINT64 = 2, 3, 19  # Positions in the method tables
SIIGBF_BIGGERSIZEOK, SIIGBF_THUMBNAILONLY = 0x1, 0x8
COINIT_APARTMENTTHREADED = 2

shell32.SHCreateItemFromParsingName.argtypes = (
    wintypes.LPCWSTR, ctypes.c_void_p, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))
gdi32.GetObjectW.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p)
gdi32.DeleteObject.argtypes = (wintypes.HANDLE,)
gdi32.GetDIBits.argtypes = (
    wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT)
user32.GetDC.restype = wintypes.HDC
user32.GetDC.argtypes = (wintypes.HWND,)
user32.ReleaseDC.argtypes = (wintypes.HWND, wintypes.HDC)


def _call(item, method, *arguments):
    """Arguments are (type, value) pairs. Returns an HRESULT."""
    table = ctypes.cast(item, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    prototype = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *[type_ for type_, _ in arguments])
    return prototype(table[method])(item, *[value for _, value in arguments])


class _ShellItem(object):
    def __init__(self, path, interface):
        self.path, self.interface = path, interface
        self.item = ctypes.c_void_p()

    def __enter__(self):
        result = shell32.SHCreateItemFromParsingName(self.path, None, ctypes.byref(self.interface), ctypes.byref(self.item))
        return self.item if result == 0 else None

    def __exit__(self, *_):
        if self.item:
            _call(self.item, RELEASE)


def duration(path):
    """Seconds, or None if Windows does not know."""
    with _ShellItem(path, IID_IShellItem2) as item:
        value = ctypes.c_uint64()
        if item and _call(
                item, GET_UINT64, (ctypes.POINTER(PROPERTYKEY), ctypes.byref(PKEY_Media_Duration)),
                (ctypes.POINTER(ctypes.c_uint64), ctypes.byref(value))) == 0 and value.value:
            return value.value / 10000000.0
    return None


def thumbnail(path, size):
    """A QImage, or None if there is no thumbnail for this type of file."""
    bitmap = wintypes.HBITMAP()
    with _ShellItem(path, IID_IShellItemImageFactory) as item:
        if not item or _call(
                item, GET_IMAGE, (wintypes.SIZE, wintypes.SIZE(size, size)),
                (ctypes.c_int, SIIGBF_BIGGERSIZEOK | SIIGBF_THUMBNAILONLY),
                (ctypes.POINTER(wintypes.HBITMAP), ctypes.byref(bitmap))) != 0:
            return None
    try:
        details = BITMAP()
        gdi32.GetObjectW(bitmap, ctypes.sizeof(details), ctypes.byref(details))
        width, height = details.bmWidth, details.bmHeight
        header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
        pixels = ctypes.create_string_buffer(width * height * 4)
        screen = user32.GetDC(None)
        lines = gdi32.GetDIBits(screen, bitmap, 0, height, pixels, ctypes.byref(header), 0)
        user32.ReleaseDC(None, screen)
        if not lines:
            return None
        # copy() because the image would otherwise keep using the buffer
        image = QtGui.QImage(pixels.raw, width, height, width * 4, QtGui.QImage.Format_RGB32).copy()
        return image.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    finally:
        gdi32.DeleteObject(bitmap)


class Workers(object):
    """Daemon threads, as a network drive which does not answer must not keep Syncplay from closing.

    The newest request is handled first, which is the one for what is on the screen now.
    """
    def __init__(self, count=2):
        self._queue = queue.LifoQueue()
        for _ in range(count):
            threading.Thread(target=self._work, daemon=True).start()

    def run(self, function, *arguments):
        self._queue.put((function, arguments))

    def clear(self):
        try:
            while True:
                self._queue.get_nowait()
        except queue.Empty:
            pass

    def _work(self):
        ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED)
        while True:
            function, arguments = self._queue.get()
            try:
                function(*arguments)
            except Exception as error:  # One bad file must not end the thread
                print("Could not read media information: {}".format(error))
