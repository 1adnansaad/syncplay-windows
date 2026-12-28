"""Read Windows video associations without opening files or changing defaults."""
import ctypes as ct
import os


def _method(interface, slot, *args):
    table = ct.cast(interface, ct.POINTER(ct.POINTER(ct.c_void_p))).contents
    return ct.WINFUNCTYPE(ct.c_long, ct.c_void_p, *args)(table[slot])


def _paths(extension):
    ptr = ct.c_void_p
    enum = ptr()
    discover = ct.windll.shell32.SHAssocEnumHandlers
    discover.argtypes = [ct.c_wchar_p, ct.c_int, ct.POINTER(ptr)]
    discover.restype = ct.c_long
    if discover(extension, 0, ct.byref(enum)) != 0 or not enum:
        return
    try:
        # IEnumAssocHandlers::Next follows the three IUnknown methods.
        next_handler = _method(enum, 3, ct.c_ulong, ct.POINTER(ptr), ct.POINTER(ct.c_ulong))
        handler, count = ptr(), ct.c_ulong()
        while next_handler(enum, 1, ct.byref(handler), ct.byref(count)) == 0 and count.value:
            try:
                name = ct.c_wchar_p()
                get_name = _method(handler, 3, ct.POINTER(ct.c_wchar_p))  # IAssocHandler::GetName
                if get_name(handler, ct.byref(name)) == 0 and name:
                    try:
                        yield name.value
                    finally:
                        ct.windll.ole32.CoTaskMemFree(name)
            finally:
                _method(handler, 2)(handler)  # IUnknown::Release
    finally:
        _method(enum, 2)(enum)


def video_players(factory):
    import pythoncom

    players = {}
    pythoncom.CoInitialize()
    try:
        for extension in ('.mp4', '.mkv', '.avi'):
            try:
                for path in _paths(extension):
                    key = os.path.normcase(path)
                    if key in players or not key.endswith('.exe') or not os.path.isabs(path):
                        continue
                    # Windows Media Player also matches the MPlayer substring check.
                    if os.path.basename(key) == 'wmplayer.exe':
                        continue
                    if os.path.isfile(path) and factory.getPlayerByPath(path):
                        players[key] = path
            except (AttributeError, OSError):
                continue  # Keep the ordinary player search available on Shell errors.
    finally:
        pythoncom.CoUninitialize()
    return list(players.values())
