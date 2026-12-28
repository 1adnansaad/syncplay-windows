import os
from syncplay.utils import isWindows, isWindowsConsole

if "QT_PREFERRED_BINDING" not in os.environ:
    os.environ["QT_PREFERRED_BINDING"] = os.pathsep.join(
        ["PySide6", "PySide2", "PySide", "PyQt5", "PyQt4"]
    )

guiImportError = None
if not isWindowsConsole():
    try:
        if isWindows():
            from syncplay.ui.room.window import RoomWindow as GraphicalUI
        else:
            from syncplay.ui.gui import MainWindow as GraphicalUI
    except (ImportError, AttributeError) as e:
        guiImportError = e
from syncplay.ui.consoleUI import ConsoleUI


def getUi(graphical=True, passedBar=None):
    if graphical and not isWindowsConsole():
        if guiImportError:
            raise guiImportError
        ui = GraphicalUI(passedBar=passedBar)
    else:
        ui = ConsoleUI()
        ui.setDaemon(True)
        ui.start()
    return ui
