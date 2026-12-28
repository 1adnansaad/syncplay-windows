"""Windows 11 look: colours, style sheet, icon font and the Mica backdrop."""
import sys
import winreg

from syncplay import constants
from syncplay.ui.gui import isDarkMode
from syncplay.ui.room import logic, winapi
from syncplay.vendor.Qt import QtGui, QtWidgets
from syncplay.vendor.Qt.QtCore import Qt

DARK = bool(isDarkMode)
FONT = "'Segoe UI Variable Text', 'Segoe UI'"
ICON_FONT = "'Segoe Fluent Icons', 'Segoe MDL2 Assets'"  # Windows 11 and 10, with the same characters

ICONS = {
    "back": "\ue72b", "forward": "\ue72a", "up": "\ue74a", "refresh": "\ue72c", "list": "\ue8fd", "thumbnails": "\ue8a9",
    "places": "\ue8b7", "settings": "\ue713", "more": "\ue712", "previous": "\ue892", "next": "\ue893", "play": "\ue768",
    "pause": "\ue769", "volume": "\ue767", "send": "\ue724", "close": "\ue711", "folder": "\ue8b7", "drive": "\ueda2",
    "file": "\ue8a5", "video": "\ue714", "audio": "\ue8d6", "check": "\ue73e", "clear": "\ue894",
}


def _registryValue(path, name, default):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return default


def _accentColour(dark=DARK):
    # Stored as ABGR
    value = _registryValue(r"Software\Microsoft\Windows\DWM", "AccentColor", 0xFFD47800)
    colour = QtGui.QColor(value & 0xFF, value >> 8 & 0xFF, value >> 16 & 0xFF)
    # Keep it readable as text and next to its own label
    hue, saturation, lightness = colour.hslHueF(), colour.hslSaturationF(), colour.lightnessF()
    lightness = min(max(lightness, 0.62), 0.8) if dark else min(lightness, 0.40)
    return QtGui.QColor.fromHslF(max(hue, 0.0), saturation, lightness)


ACCENT = _accentColour().name()
if DARK:
    WINDOW, CARD, CONTROL, HOVER, STROKE = "#202020", "#2b2b2b", "#373737", "#424242", "#454545"
    TEXT, SUBTLE, ON_ACCENT, ERROR = "#ffffff", "#c8c8c8", "#000000", "#ff99a4"
    LEVELS = {logic.IN_SYNC: "#6ccb5f", logic.CLOSE: "#fce100", logic.APART: "#ff99a4", logic.UNKNOWN: "#a8a8a8"}
else:
    WINDOW, CARD, CONTROL, HOVER, STROKE = "#f3f3f3", "#ffffff", "#fbfbfb", "#ececec", "#d1d1d1"
    TEXT, SUBTLE, ON_ACCENT, ERROR = "#1a1a1a", "#5a5a5a", "#ffffff", "#b3171f"
    LEVELS = {logic.IN_SYNC: "#0f6b0f", logic.CLOSE: "#855600", logic.APART: "#b3171f", logic.UNKNOWN: "#5f5f5f"}
TEXT_ON_VIDEO, OVERLAY_ACCENT = "#ffffff", _accentColour(True).name()  # The overlay is always dark
OVERLAY_LEVELS = {logic.IN_SYNC: "#8ee283", logic.CLOSE: "#fce100", logic.APART: "#ffbcc3", logic.UNKNOWN: "#d0d0d0"}


def styleSheet():
    return """
* {{ font-family: {font}; font-size: 13px; }}
#roomRoot {{ background: {window}; color: {text}; }}
#roomRoot QWidget {{ color: {text}; }}
#card {{ background: {card}; border: 1px solid {stroke}; border-radius: 8px; }}
#title {{ font-family: 'Segoe UI Variable Display', 'Segoe UI'; font-size: 20px; font-weight: 600; }}
#heading {{ font-size: 14px; font-weight: 600; }}
#subtle {{ color: {subtle}; }}
#errorText {{ color: {error}; }}
#banner {{ background: {control}; border: 1px solid {accent}; border-radius: 8px; }}
QToolButton, QPushButton, QComboBox, QSpinBox, QDoubleSpinBox, QKeySequenceEdit QLineEdit {{
    background: {control}; border: 1px solid {stroke}; border-radius: 4px; padding: 5px 10px; min-height: 18px; }}
QToolButton {{ padding: 5px; }}
QToolButton:hover, QPushButton:hover, QComboBox:hover {{ background: {hover}; }}
QToolButton:disabled, QPushButton:disabled, QLineEdit:disabled {{ color: {unavailable}; }}
QToolButton#flat {{ background: transparent; border: 1px solid transparent; }}
QToolButton#flat:hover {{ background: {hover}; }}
QToolButton#flat:checked {{ border-bottom: 3px solid {accent}; font-weight: 600; }}
QToolButton:checked {{ background: {hover}; border: 1px solid {accent}; }}
QToolButton#glyph {{ font-family: {icons}; font-size: 15px; min-width: 18px; background: transparent; border: 1px solid transparent; }}
QToolButton#glyph:hover {{ background: {hover}; }}
QToolButton#glyph:checked {{ background: {hover}; border: 1px solid {accent}; }}
QToolButton::menu-indicator {{ image: none; }}
QPushButton#primary {{ background: {accent}; color: {onAccent}; border: 1px solid {accent}; font-size: 15px; font-weight: 600; min-height: 28px; }}
QPushButton#primary[state="cancelReady"] {{ background: {control}; color: {text}; }}
QPushButton#primary:disabled {{ background: {control}; color: {unavailable}; border-color: {stroke}; }}
QToolButton:focus, QPushButton:focus, QComboBox:focus, QAbstractItemView:focus, QTextBrowser:focus, QToolButton#glyph:focus,
QToolButton#flat:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border: 2px solid {text}; }}
QPushButton#primary:focus {{ border: 2px solid {text}; }}
QLineEdit {{ background: {control}; border: 1px solid {stroke}; border-bottom: 2px solid {subtle}; border-radius: 4px; padding: 5px 8px;
    selection-background-color: {accent}; selection-color: {onAccent}; }}
QLineEdit:focus {{ border-bottom: 2px solid {accent}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QLineEdit {{ border: none; padding: 0; }}
QAbstractItemView, QTextBrowser {{ background: transparent; border: 2px solid transparent; border-radius: 6px; outline: none;
    selection-background-color: {hover}; selection-color: {text}; }}
QComboBox QAbstractItemView {{ background: {card}; border: 1px solid {stroke}; }}
QHeaderView::section {{ background: transparent; border: none; padding: 4px; color: {subtle}; }}
QMenu {{ background: {card}; color: {text}; border: 1px solid {stroke}; border-radius: 8px; padding: 4px; }}
QMenu::item {{ padding: 6px 24px 6px 28px; border-radius: 4px; }}
QMenu::item:selected {{ background: {hover}; }}
QMenu::item:disabled {{ color: {unavailable}; }}
QMenu::separator {{ height: 1px; background: {stroke}; margin: 4px 8px; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ background: transparent; padding: 6px 10px; border: 2px solid transparent; border-bottom: 3px solid transparent; }}
QTabBar::tab:selected {{ border-bottom: 3px solid {accent}; font-weight: 600; }}
QTabBar::tab:hover {{ background: {hover}; border-radius: 4px; }}
QTabBar:focus {{ border: 1px solid {text}; border-radius: 4px; }}
QSplitter::handle {{ background: transparent; }}
QSplitter::handle:hover {{ background: {accent}; }}
QSlider::groove:horizontal {{ height: 4px; background: {stroke}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {accent}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 14px; height: 14px; margin: -6px 0; border-radius: 8px; background: {accent}; border: 1px solid {card}; }}
QSlider::handle:horizontal:focus {{ border: 2px solid {text}; }}
QSlider::sub-page:horizontal:disabled, QSlider::handle:horizontal:disabled {{ background: {stroke}; }}
QScrollBar:vertical {{ width: 10px; background: transparent; margin: 0; }}
QScrollBar:horizontal {{ height: 10px; background: transparent; margin: 0; }}
QScrollBar::handle {{ background: {subtle}; border-radius: 3px; margin: 2px; min-height: 28px; min-width: 28px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; border: none; width: 0; height: 0; }}
QGroupBox {{ border: none; margin-top: 26px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 2px; top: 4px; }}
QToolTip {{ background: {card}; color: {text}; border: 1px solid {stroke}; padding: 4px; }}
""".format(
        font=FONT, icons=ICON_FONT, window="transparent" if usesBackdrop() else WINDOW, card=CARD, control=CONTROL, hover=HOVER,
        stroke=STROKE, text=TEXT, subtle=SUBTLE, onAccent=ON_ACCENT, accent=ACCENT, error=ERROR,
        unavailable="#8a8a8a" if DARK else "#8d8d8d")


def usesBackdrop():
    """Windows 11 22H2 onwards, unless the user has turned off transparency or uses a contrast theme."""
    return (
        sys.getwindowsversion().build >= 22621 and
        bool(_registryValue(r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "EnableTransparency", 1)) and
        not winapi.isHighContrast())


def prepareWindow(window):
    """Has to be called before the window is shown for the first time."""
    if usesBackdrop():
        window.setAttribute(Qt.WA_TranslucentBackground)


def decorateWindow(window):
    hwnd = int(window.winId())
    winapi.setWindowAttribute(hwnd, winapi.DWMWA_USE_IMMERSIVE_DARK_MODE, DARK)
    if usesBackdrop():
        winapi.extendFrame(hwnd)
        winapi.setWindowAttribute(hwnd, winapi.DWMWA_SYSTEMBACKDROP_TYPE, winapi.DWMSBT_MAINWINDOW)


def iconFont(size):
    font = QtGui.QFont()
    font.setFamilies(["Segoe Fluent Icons", "Segoe MDL2 Assets"]) if hasattr(font, "setFamilies") \
        else font.setFamily("Segoe MDL2 Assets")
    font.setPixelSize(size)
    return font


def glyphButton(icon, name, checkable=False):
    button = QtWidgets.QToolButton()
    button.setObjectName("glyph")
    button.setText(ICONS[icon])
    button.setCheckable(checkable)
    button.setFocusPolicy(Qt.StrongFocus)
    describe(button, name)
    return button


def describe(widget, name, tooltip=None):
    widget.setAccessibleName(name)
    widget.setToolTip(tooltip or name)


def label(text="", style=None):
    widget = QtWidgets.QLabel(text)
    widget.setTextFormat(Qt.PlainText)  # Names and messages are written by other people
    if style:
        widget.setObjectName(style)
    return widget


NOTICE_COLOURS = {constants.NOTICE_JOIN: LEVELS[logic.IN_SYNC], constants.NOTICE_LEAVE: LEVELS[logic.CLOSE]}
