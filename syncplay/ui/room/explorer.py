"""Browser for local media. Nothing it shows or remembers leaves this computer."""
import os
import time

from syncplay.messages import getMessage
from syncplay.ui.room import files, logic, shell_media, theme, winapi
from syncplay.utils import formatSize, isSamePath, open_system_file_browser
from syncplay.vendor.Qt import QtCore, QtGui, QtWidgets, IsPySide6
from syncplay.vendor.Qt.QtCore import Qt, QSettings

if IsPySide6:
    from PySide6.QtCore import QStandardPaths
    from PySide6.QtGui import QShortcut
else:
    from PySide2.QtCore import QStandardPaths
    from PySide2.QtWidgets import QShortcut

THIS_PC = ""  # Used as the path of the list of drives
THUMBNAIL_SIZE, THUMBNAIL_HEIGHT = 144, 81
RECENT_COUNT = 8
SIDEBAR_MINIMUM_WIDTH = 620
COLUMNS = ("name", "size", "modified")
ENTRY_ROLE = Qt.UserRole + 1


def readList(settings, name):
    value = settings.value(name, [])
    return [value] if isinstance(value, str) else list(value or [])  # Lists of one are stored as text


def emptyPixmap(width, height):
    pixmap = QtGui.QPixmap(width * 2, height * 2)  # Sharp up to 200 %
    pixmap.fill(Qt.transparent)
    return pixmap


def glyphIcon(name, colour, size=16, width=None):
    pixmap = emptyPixmap(width or size, size)
    painter = QtGui.QPainter(pixmap)
    painter.setFont(theme.iconFont(int(size * (1.7 if width is None else 1))))
    painter.setPen(QtGui.QColor(colour))
    painter.drawText(pixmap.rect(), Qt.AlignCenter, theme.ICONS[name])
    painter.end()
    return QtGui.QIcon(pixmap)


def iconName(entry):
    if entry.isFolder:
        return "folder" if os.path.dirname(entry.path) != entry.path else "drive"
    extension = files.extension(entry.name)
    return "video" if extension in files.VIDEO else "audio" if extension in files.AUDIO else "file"


class FileModel(QtCore.QAbstractTableModel):
    thumbnailWanted = QtCore.Signal(str)

    def __init__(self, parent=None):
        super(FileModel, self).__init__(parent)
        self.entries = []
        self.watched = set()
        self.loadedPath = None
        self.showThumbnails = False
        self._thumbnails = {}  # Path to icon, or None while it is being looked for
        names = ("folder", "drive", "video", "audio", "file")
        colours = {name: theme.ACCENT if name in ("folder", "drive") else theme.SUBTLE for name in names}
        self._icons = {name: glyphIcon(name, colours[name]) for name in names}
        # As large as thumbnails, because the view lays out all items like the first one
        self._largeIcons = {
            name: glyphIcon(name, colours[name], THUMBNAIL_HEIGHT, THUMBNAIL_SIZE) for name in names}

    def show(self, entries):
        self.beginResetModel()
        self.entries = entries
        self.endResetModel()

    def rowCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.entries)

    def columnCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return (getMessage("filename-heading-label"), getMessage("size-heading-label"), getMessage("room-modified"))[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        entry = self.entries[index.row()]
        column = COLUMNS[index.column()]
        isWatched = entry.path in self.watched
        if role == ENTRY_ROLE:
            return entry
        if role == Qt.DisplayRole:
            if column == "name":
                return ("\u2713 " if isWatched else "") + entry.name
            if column == "size":
                return "" if entry.isFolder else formatSize(entry.size)
            return time.strftime("%x", time.localtime(entry.modified)) if entry.modified else ""
        if role == Qt.DecorationRole and column == "name":
            return self._icon(entry)
        if role in (Qt.ToolTipRole, Qt.AccessibleTextRole) and column == "name":
            return entry.name + (" ({})".format(getMessage("room-watched")) if isWatched else "")
        if role == Qt.FontRole and self.loadedPath and isSamePath(entry.path, self.loadedPath):
            font = QtGui.QFont()
            font.setBold(True)
            return font
        if role == Qt.ForegroundRole and (isWatched or column != "name"):
            return QtGui.QBrush(QtGui.QColor(theme.SUBTLE))
        return None

    def _icon(self, entry):
        if self.showThumbnails and not entry.isFolder and files.isMedia(entry.name):
            if entry.path not in self._thumbnails:
                self._thumbnails[entry.path] = None
                self.thumbnailWanted.emit(entry.path)
            if self._thumbnails[entry.path]:
                return self._thumbnails[entry.path]
        return (self._largeIcons if self.showThumbnails else self._icons)[iconName(entry)]

    def setThumbnail(self, path, image):
        pixmap = emptyPixmap(THUMBNAIL_SIZE, THUMBNAIL_HEIGHT)
        image = image.scaled(pixmap.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        painter = QtGui.QPainter(pixmap)
        painter.drawImage((pixmap.width() - image.width()) // 2, (pixmap.height() - image.height()) // 2, image)
        painter.end()
        self._thumbnails[path] = QtGui.QIcon(pixmap)
        self._updateRow(path)

    def forgetPendingThumbnails(self):
        self._thumbnails = {path: icon for path, icon in self._thumbnails.items() if icon}
        if len(self._thumbnails) > 500:
            self._thumbnails = {}

    def setWatched(self, paths):
        self.watched = paths
        if self.entries:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.entries) - 1, len(COLUMNS) - 1))

    def _updateRow(self, path):
        row = self.rowOf(path)
        if row is not None:
            self.dataChanged.emit(self.index(row, 0), self.index(row, 0))

    def rowOf(self, path):
        for row, entry in enumerate(self.entries):
            if entry.path == path or isSamePath(entry.path, path):
                return row
        return None

    def flags(self, index):
        flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        if index.isValid() and not self.entries[index.row()].isFolder:
            flags |= Qt.ItemIsDragEnabled
        return flags

    def mimeTypes(self):
        return ["text/uri-list"]

    def supportedDragActions(self):
        return Qt.CopyAction  # So that nothing can ever be moved or deleted by dragging

    def mimeData(self, indexes):
        data = QtCore.QMimeData()
        rows = sorted({index.row() for index in indexes})
        data.setUrls([QtCore.QUrl.fromLocalFile(self.entries[row].path) for row in rows if not self.entries[row].isFolder])
        return data


class MediaExplorer(QtWidgets.QWidget):
    loadRequested = QtCore.Signal(str)
    playlistRequested = QtCore.Signal(list)
    _folderRead = QtCore.Signal(int, object, object, bool)  # Results of the workers, which arrive on this thread
    _watchedFound = QtCore.Signal(int, object)
    _thumbnailRead = QtCore.Signal(str, object)
    _durationRead = QtCore.Signal(str, object)

    def __init__(self, session):
        super(MediaExplorer, self).__init__()
        self.session = session
        self.path = None
        self._request = 0  # Answers to older requests are ignored
        self._entries = []
        self._history, self._position = [], -1
        self._selectAfterReading = None
        self._limited = False
        self._duration = {}
        self._drives = []
        self._workers = shell_media.Workers()
        self._folderWorkers = shell_media.Workers(4)  # Separate, as a dead network drive can block one for long
        self._watcher = QtCore.QFileSystemWatcher(self)
        self._refreshTimer = QtCore.QTimer(self)
        self._refreshTimer.setSingleShot(True)
        self._refreshTimer.setInterval(700)
        self._refreshTimer.timeout.connect(self.refresh)
        self._watcher.directoryChanged.connect(lambda _: self._refreshTimer.start())
        self._build()
        self._folderRead.connect(self._showFolder)
        self._watchedFound.connect(lambda request, paths: self.model.setWatched(paths) if request == self._request else None)
        self._thumbnailRead.connect(self.model.setThumbnail)
        self._durationRead.connect(self._showDuration)
        self.model.thumbnailWanted.connect(lambda path: self._workers.run(self._readThumbnail, path))
        session.ticked.connect(self._updateDrives)
        session.changed.connect(self._sessionChanged)
        self._loadSettings()

    # Layout

    def _build(self):
        self.backButton = theme.glyphButton("back", getMessage("room-back"))
        self.forwardButton = theme.glyphButton("forward", getMessage("room-forward"))
        self.upButton = theme.glyphButton("up", getMessage("room-up"))
        self.refreshButton = theme.glyphButton("refresh", getMessage("room-refresh"))
        self.placesButton = theme.glyphButton("places", getMessage("room-places"))
        self.placesMenu = QtWidgets.QMenu(self)
        self.placesButton.setMenu(self.placesMenu)
        self.placesButton.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        self.pathEdit = QtWidgets.QLineEdit()
        self.pathEdit.setPlaceholderText(getMessage("room-this-pc"))
        theme.describe(self.pathEdit, getMessage("room-path"))
        self.searchEdit = QtWidgets.QLineEdit()
        self.searchEdit.setPlaceholderText(getMessage("room-search"))
        self.searchEdit.setClearButtonEnabled(True)
        theme.describe(self.searchEdit, getMessage("room-search"), getMessage("room-search-tooltip"))
        self.filterBox = QtWidgets.QComboBox()
        theme.describe(self.filterBox, getMessage("room-filter"))
        for name in ("media", "video", "audio", "all"):
            self.filterBox.addItem(getMessage("room-filter-" + name), name)
        self.listButton = theme.glyphButton("list", getMessage("room-view-list"), checkable=True)
        self.thumbnailButton = theme.glyphButton("thumbnails", getMessage("room-view-thumbnails"), checkable=True)
        viewButtons = QtWidgets.QButtonGroup(self)
        viewButtons.addButton(self.listButton)
        viewButtons.addButton(self.thumbnailButton)

        navigation = QtWidgets.QHBoxLayout()
        navigation.setSpacing(4)
        for button in (self.placesButton, self.backButton, self.forwardButton, self.upButton):
            navigation.addWidget(button)
        navigation.addWidget(self.pathEdit, 1)
        navigation.addWidget(self.refreshButton)
        tools = QtWidgets.QHBoxLayout()
        tools.setSpacing(4)
        tools.addWidget(self.searchEdit, 1)
        for widget in (self.filterBox, self.listButton, self.thumbnailButton):
            tools.addWidget(widget)

        self.places = QtWidgets.QListWidget()
        self.places.setAccessibleName(getMessage("room-places"))
        self.places.setFixedWidth(150)
        self.places.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.places.setContextMenuPolicy(Qt.CustomContextMenu)
        self.model = FileModel(self)
        self.table = QtWidgets.QTreeView()
        self.table.setRootIsDecorated(False)
        self.table.setUniformRowHeights(True)
        self.table.setIconSize(QtCore.QSize(18, 18))
        self.table.setSortingEnabled(True)
        self.grid = QtWidgets.QListView()
        self.grid.setViewMode(QtWidgets.QListView.IconMode)
        self.grid.setResizeMode(QtWidgets.QListView.Adjust)
        self.grid.setUniformItemSizes(True)
        self.grid.setWordWrap(True)
        self.grid.setIconSize(QtCore.QSize(THUMBNAIL_SIZE, THUMBNAIL_HEIGHT))
        self.grid.setGridSize(QtCore.QSize(THUMBNAIL_SIZE + 16, THUMBNAIL_HEIGHT + 48))
        self.views = QtWidgets.QStackedWidget()
        for view in (self.table, self.grid):
            view.setModel(self.model)
            view.setAccessibleName(getMessage("room-files"))
            view.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
            view.setDragEnabled(True)
            view.setDragDropMode(QtWidgets.QAbstractItemView.DragOnly)
            view.setTextElideMode(Qt.ElideMiddle)
            view.setContextMenuPolicy(Qt.CustomContextMenu)
            view.customContextMenuRequested.connect(self._openMenu)
            view.activated.connect(self._activate)
            view.viewport().installEventFilter(self)
            self.views.addWidget(view)
        self.grid.setSelectionModel(self.table.selectionModel())
        self.table.selectionModel().selectionChanged.connect(lambda *_: self._showSelection())
        header = self.table.header()
        header.setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        for column in (1, 2):
            header.setSectionResizeMode(column, QtWidgets.QHeaderView.ResizeToContents)
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(50)
        header.setSortIndicator(0, Qt.AscendingOrder)
        self.status = theme.label(style="subtle")
        self.status.setWordWrap(True)
        self.selected = theme.label(style="subtle")
        self.selected.setMinimumWidth(40)
        self.selected.setWordWrap(True)

        content = QtWidgets.QHBoxLayout()
        content.addWidget(self.places)
        content.addWidget(self.views, 1)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 8)
        layout.setSpacing(6)
        layout.addLayout(navigation)
        layout.addLayout(tools)
        layout.addLayout(content, 1)
        layout.addWidget(self.status)
        layout.addWidget(self.selected)

        self.backButton.clicked.connect(lambda: self._step(-1))
        self.forwardButton.clicked.connect(lambda: self._step(1))
        self.upButton.clicked.connect(self.goUp)
        self.refreshButton.clicked.connect(self.refresh)
        self.pathEdit.returnPressed.connect(self._goToTypedPath)
        self.searchEdit.textChanged.connect(self._filterChanged)
        self.searchEdit.returnPressed.connect(self._searchSubfolders)
        self.filterBox.currentIndexChanged.connect(self._filterChanged)
        self.thumbnailButton.toggled.connect(self._setThumbnailView)
        header.sortIndicatorChanged.connect(lambda *_: self._arrange())
        self.places.itemClicked.connect(self._placeChosen)
        self.places.itemActivated.connect(self._placeChosen)
        self.places.customContextMenuRequested.connect(self._openPlaceMenu)
        for keys, function in (("Alt+Left", lambda: self._step(-1)), ("Alt+Right", lambda: self._step(1)),
                               ("Alt+Up", self.goUp), ("F5", self.refresh), ("Ctrl+F", self.searchEdit.setFocus),
                               ("Ctrl+L", self.pathEdit.setFocus)):
            shortcut = QShortcut(QtGui.QKeySequence(keys), self)
            shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            shortcut.activated.connect(function)

    def resizeEvent(self, event):
        super(MediaExplorer, self).resizeEvent(event)
        wide = event.size().width() >= SIDEBAR_MINIMUM_WIDTH
        self.places.setVisible(wide)
        self.placesButton.setVisible(not wide)
        self.table.setColumnHidden(2, event.size().width() < 420)

    def eventFilter(self, watched, event):
        if event.type() == QtCore.QEvent.MouseButtonPress and event.button() in (Qt.BackButton, Qt.ForwardButton):
            self._step(-1 if event.button() == Qt.BackButton else 1)
            return True
        return super(MediaExplorer, self).eventFilter(watched, event)

    # Settings

    @staticmethod
    def _settings():
        return QSettings("Syncplay", "RoomWindow")

    def _loadSettings(self):
        settings = self._settings()
        self.pinned = readList(settings, "pinnedFolders")
        self.recent = readList(settings, "recentFolders")
        self.filterBox.setCurrentIndex(max(0, self.filterBox.findData(settings.value("fileFilter", "media"))))
        thumbnails = settings.value("thumbnails", "false") == "true"
        self.thumbnailButton.setChecked(thumbnails)
        self.listButton.setChecked(not thumbnails)
        self._updateDrives()
        self.goTo(settings.value("folder", None) or self._standardFolders()[0][1])

    def saveSettings(self):
        settings = self._settings()
        settings.setValue("pinnedFolders", self.pinned)
        settings.setValue("recentFolders", self.recent)
        settings.setValue("fileFilter", self.filterBox.currentData())
        settings.setValue("thumbnails", self.thumbnailButton.isChecked())
        settings.setValue("folder", self.path or "")

    # Places

    @staticmethod
    def _standardFolders():
        folders = []
        for name, location in (
                ("videos", QStandardPaths.MoviesLocation), ("downloads", QStandardPaths.DownloadLocation),
                ("desktop", QStandardPaths.DesktopLocation), ("music", QStandardPaths.MusicLocation),
                ("home", QStandardPaths.HomeLocation)):
            path = QStandardPaths.writableLocation(location)
            if path:
                folders.append((getMessage("room-" + name), os.path.normpath(path)))
        return folders

    def _updateDrives(self):
        drives = winapi.drives()
        if drives != self._drives:
            self._drives = drives
            self._listPlaces()

    def _listPlaces(self):
        def folderName(path):
            return os.path.basename(path) or path

        self.places.clear()
        self.placesMenu.clear()
        for title, icon, folders in (
                (None, "folder", [(getMessage("room-this-pc"), THIS_PC)]),
                ("pinned", "folder", [(folderName(path), path) for path in self.pinned]),
                ("common", "folder", self._standardFolders()),
                ("drives", "drive", [(drive, drive) for drive in self._drives]),
                ("recent", "folder", [(folderName(path), path) for path in self.recent])):
            if not folders:
                continue
            if title:
                heading = QtWidgets.QListWidgetItem(getMessage("room-" + title))
                heading.setFlags(Qt.NoItemFlags)
                heading.setForeground(QtGui.QColor(theme.SUBTLE))
                self.places.addItem(heading)
                self.placesMenu.addSeparator()
                self.placesMenu.addAction(getMessage("room-" + title)).setEnabled(False)
            for name, path in folders:
                item = QtWidgets.QListWidgetItem(glyphIcon("drive" if path == THIS_PC else icon, theme.ACCENT), name)
                item.setData(Qt.UserRole, path)
                item.setToolTip(path or name)
                self.places.addItem(item)
                self.placesMenu.addAction(item.icon(), name.replace("&", "&&"), lambda path=path: self.goTo(path))

    def _placeChosen(self, item):
        if item.data(Qt.UserRole) is not None and item.data(Qt.UserRole) != self.path:
            self.goTo(item.data(Qt.UserRole))

    def _openPlaceMenu(self, position):
        item = self.places.itemAt(position)
        if item and item.data(Qt.UserRole):
            menu = QtWidgets.QMenu(self)
            self._addPinAction(menu, item.data(Qt.UserRole))
            menu.exec_(self.places.viewport().mapToGlobal(position))

    def _addPinAction(self, menu, path):
        isPinned = any(isSamePath(path, pinned) for pinned in self.pinned)
        menu.addAction(getMessage("room-unpin-folder" if isPinned else "room-pin-folder"), lambda: self._setPinned(path, not isPinned))

    def _setPinned(self, path, pinned):
        self.pinned = [other for other in self.pinned if not isSamePath(other, path)] + ([path] if pinned else [])
        self._listPlaces()
        self.saveSettings()

    def _addRecent(self, path):
        self.recent = ([path] + [other for other in self.recent if not isSamePath(other, path)])[:RECENT_COUNT]
        self._listPlaces()
        self.saveSettings()

    # Navigation

    def goTo(self, path, select=None, remember=True):
        if remember and path != self.path:
            self._history = self._history[:self._position + 1] + [path]
            self._position = len(self._history) - 1
        if path != self.path:
            self.searchEdit.blockSignals(True)
            self.searchEdit.clear()
            self.searchEdit.blockSignals(False)
        self.path = path
        self._selectAfterReading = select
        self.pathEdit.setText(path)
        self.backButton.setEnabled(self._position > 0)
        self.forwardButton.setEnabled(self._position + 1 < len(self._history))
        self.upButton.setEnabled(path != THIS_PC)
        self._read(getMessage("room-loading"), self._readFolder, path)

    def _step(self, step):
        if 0 <= self._position + step < len(self._history):
            self._position += step
            self.goTo(self._history[self._position], remember=False)

    def goUp(self):
        if self.path:
            parent = os.path.dirname(self.path)
            self.goTo(THIS_PC if parent == self.path else parent, select=self.path)

    def refresh(self):
        if self.path is None:
            return
        entry = self._selectedEntry()
        self.goTo(self.path, select=entry.path if entry else None, remember=False)

    def _goToTypedPath(self):
        path = os.path.expandvars(self.pathEdit.text().strip().strip('"'))
        if not path:
            self.goTo(THIS_PC)
        elif files.isMedia(path):
            self.goTo(os.path.dirname(os.path.abspath(path)), select=os.path.abspath(path))
        else:
            self.goTo(os.path.abspath(path + "\\" if path.endswith(":") else path))

    def openDropped(self, path):
        if os.path.isdir(path):
            self.goTo(os.path.abspath(path))
        else:
            self._load(os.path.abspath(path))

    # Reading. The functions called _read... run in a worker

    def _read(self, message, function, *arguments):
        self._request += 1
        self._workers.clear()
        self.model.forgetPendingThumbnails()
        self.status.setText(message)
        self.status.show()
        if self._watcher.directories():
            self._watcher.removePaths(self._watcher.directories())
        self._folderWorkers.run(function, self._request, *arguments)

    def _readFolder(self, request, path):
        try:
            if path == THIS_PC:
                entries = [files.Entry(drive, drive, True, 0, 0, False) for drive in winapi.drives()]
            else:
                entries = files.readFolder(path)
        except PermissionError:
            self._folderRead.emit(request, None, getMessage("room-folder-denied").format(path), False)
        except (OSError, ValueError):
            self._folderRead.emit(request, None, getMessage("room-folder-missing").format(path), False)
        else:
            self._folderRead.emit(request, entries, None, False)
            self._findWatched(request, entries)

    def _readSearch(self, request, path, text, filterName):
        entries, limited = files.search(path, text, filterName, lambda: request != self._request)
        self._folderRead.emit(request, entries, None, limited)
        self._findWatched(request, entries)

    def _findWatched(self, request, entries):
        client = self.session.client
        if not client:
            return
        watched = set()
        for entry in entries:
            if request != self._request:
                return
            if not entry.isFolder and files.isMedia(entry.name) and client.watched.isWatchedFile(entry.path):
                watched.add(entry.path)
        self._watchedFound.emit(request, watched)

    def _readThumbnail(self, path):
        image = shell_media.thumbnail(path, THUMBNAIL_SIZE * 2)
        if image is not None:
            self._thumbnailRead.emit(path, image)

    def _readDuration(self, path):
        self._durationRead.emit(path, shell_media.duration(path))

    def _showFolder(self, request, entries, error, limited):
        if request != self._request:
            return
        self._entries = entries or []
        self._limited = limited
        self._arrange(error)
        if entries is not None and self.path and not self._searching():
            self._watcher.addPath(self.path)
        if self._selectAfterReading:
            self._select(self._selectAfterReading)
            self._selectAfterReading = None

    def _searching(self):
        return self._request == getattr(self, "_searchRequest", None)

    def _searchSubfolders(self):
        if self.path and self.searchEdit.text().strip():
            self._read(
                getMessage("room-searching"), self._readSearch, self.path, self.searchEdit.text(), self.filterBox.currentData())
            self._searchRequest = self._request

    def _filterChanged(self, *_):
        if self._searching():
            self.refresh()  # Back to the folder itself
        else:
            self._arrange()

    def _arrange(self, error=None):
        header = self.table.header()
        selected = self._selectedEntry()
        self.model.show(files.arrange(
            self._entries, self.filterBox.currentData(), self.searchEdit.text(),
            COLUMNS[header.sortIndicatorSection()], header.sortIndicatorOrder() == Qt.DescendingOrder))
        if selected:
            self._select(selected.path)
        message = error or (
            getMessage("room-search-limited").format(files.SEARCH_LIMIT) if self._limited
            else "" if self.model.entries else getMessage("room-folder-empty"))
        self.status.setObjectName("errorText" if error else "subtle")
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)
        self.status.setText(message)
        self.status.setVisible(bool(message))
        self._showSelection()

    def _setThumbnailView(self, thumbnails):
        self.model.showThumbnails = thumbnails
        self.views.setCurrentWidget(self.grid if thumbnails else self.table)

    # Files

    def _selectedEntries(self):
        rows = sorted({index.row() for index in self.table.selectionModel().selectedIndexes()})
        return [self.model.entries[row] for row in rows if row < len(self.model.entries)]

    def _selectedEntry(self):
        entries = self._selectedEntries()
        return entries[0] if entries else None

    def _select(self, path):
        row = self.model.rowOf(path)
        if row is not None:
            index = self.model.index(row, 0)
            self.table.selectionModel().setCurrentIndex(
                index, QtCore.QItemSelectionModel.ClearAndSelect | QtCore.QItemSelectionModel.Rows)
            self.views.currentWidget().scrollTo(index)

    def _activate(self, index):
        entry = index.data(ENTRY_ROLE)
        if entry.isFolder:
            self.goTo(entry.path)
        elif files.isMedia(entry.name):
            self._load(entry.path)
        else:
            self.status.setText(getMessage("room-not-media").format(entry.name))
            self.status.show()

    def _load(self, path):
        self._addRecent(os.path.dirname(path))
        self.loadRequested.emit(path)

    def _openMenu(self, position):
        view = self.views.currentWidget()
        entries = self._selectedEntries() if view.indexAt(position).isValid() else []
        menu = QtWidgets.QMenu(self)
        if len(entries) == 1 and not entries[0].isFolder:
            menu.addAction(getMessage("room-load-paused"), lambda: self._load(entries[0].path))
        paths = [entry.path for entry in entries if not entry.isFolder]
        if paths:
            action = menu.addAction(getMessage("room-add-to-playlist"), lambda: self.playlistRequested.emit(paths))
            action.setEnabled(bool(self.session.client) and self.session.client.sharedPlaylistIsEnabled())
            self._addWatchedActions(menu, paths)
        if len(entries) == 1 and entries[0].isFolder:
            self._addPinAction(menu, entries[0].path)
        elif self.path:
            self._addPinAction(menu, self.path)
        if entries:
            menu.addAction(getMessage("open-containing-folder"), lambda: open_system_file_browser(entries[0].path))
        menu.exec_(view.viewport().mapToGlobal(position))

    def _addWatchedActions(self, menu, paths):
        watched = self.session.client.watched if self.session.client else None
        for allowed, change, text in (
                ("canMarkAsWatched", "userMarkFilesWatched", "mark-as-watched-menu-label"),
                ("canMarkAsUnwatched", "userMarkFilesUnwatched", "mark-as-unwatched-menu-label")):
            if watched and any(getattr(watched, allowed)(path) for path in paths):
                menu.addAction(getMessage(text), lambda change=change: (getattr(watched, change)(paths), self.refresh()))

    # Details of the selected file

    def _showSelection(self):
        entry = self._selectedEntry()
        if entry is None or entry.isFolder:
            self.selected.setText(getMessage("room-no-selection"))
            return
        if entry.path not in self._duration:
            self._duration[entry.path] = None
            if files.isMedia(entry.name):
                self._workers.run(self._readDuration, entry.path)
        duration = self._duration[entry.path]
        details = [entry.name, formatSize(entry.size)]
        if duration:
            details.append(logic.formatDuration(duration))
        self.selected.setText(
            " \u00b7 ".join(details) + "\n" + self._matchSummary({"name": entry.name, "size": entry.size, "duration": duration}))

    def _showDuration(self, path, duration):
        self._duration[path] = duration
        self._showSelection()

    def _matchSummary(self, file_):
        others = [person.file for person in self.session.participants() if not person.isSelf]
        if not others:
            return getMessage("room-match-none")
        counts = logic.countMatches(file_, others)
        return ", ".join(
            getMessage(text).format(counts[result]) for result, text in (
                (logic.MATCH, "room-match-same"), (logic.MISMATCH, "room-match-different"), (logic.UNKNOWN, "room-match-unknown"))
            if counts[result])

    def _sessionChanged(self):
        self.model.loadedPath = self.session.client.userlist.currentUser.file["path"] if self.session.hasFile() else None
        self._showSelection()
        self.views.currentWidget().viewport().update()
