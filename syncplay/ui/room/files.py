"""Reading folders for the media explorer. No Qt, and slow enough to belong in a worker thread."""
import collections
import os
import re
import stat

VIDEO = frozenset((
    ".3g2 .3gp .asf .avi .divx .flv .f4v .m2t .m2ts .m2v .m4v .mk3d .mkv .mov .mp4 .mpe .mpeg .mpg .mts .mxf .ogm .ogv .qt .rm "
    ".rmvb .ts .vob .webm .wmv .iso").split())
AUDIO = frozenset(
    ".aac .ac3 .aif .aiff .alac .ape .dts .flac .m4a .mka .mp2 .mp3 .oga .ogg .opus .tta .wav .wma .wv".split())
FILTERS = {"media": VIDEO | AUDIO, "video": VIDEO, "audio": AUDIO, "all": None}

SEARCH_LIMIT = 500

Entry = collections.namedtuple("Entry", "name path isFolder size modified isLink")


def extension(name):
    return os.path.splitext(name)[1].lower()


def isMedia(name):
    return extension(name) in FILTERS["media"]


def naturalKey(name):
    """Sorts 'Episode 2' before 'Episode 10'."""
    return [(1, int(part), "") if part.isdigit() and part.isascii() else (0, 0, part) for part in re.split(r"([0-9]+)", name.lower())]


SORT_KEYS = {
    "name": lambda entry: naturalKey(entry.name),
    "size": lambda entry: entry.size,
    "modified": lambda entry: entry.modified,
}


def arrange(entries, filterName, text, sortBy, descending):
    """What to show, with folders always first."""
    extensions = FILTERS[filterName]
    words = text.lower().split()
    shown = [
        entry for entry in entries
        if (entry.isFolder or extensions is None or extension(entry.name) in extensions) and
        all(word in entry.name.lower() for word in words)]
    shown.sort(key=SORT_KEYS[sortBy], reverse=descending)
    shown.sort(key=lambda entry: not entry.isFolder)
    return shown


def _entry(item):
    """None for whatever Explorer would not show, or which cannot be read."""
    try:
        details = item.stat(follow_symlinks=False)
        if details.st_file_attributes & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM):
            return None
        isFolder = item.is_dir()
        isLink = item.is_symlink() or getattr(details, "st_reparse_tag", 0) == stat.IO_REPARSE_TAG_MOUNT_POINT
        if isLink and not isFolder:
            details = os.stat(item.path)
        return Entry(item.name, item.path, isFolder, 0 if isFolder else details.st_size, details.st_mtime, isLink)
    except OSError:
        return None


def readFolder(path):
    """Raises OSError if the folder is missing or may not be opened."""
    with os.scandir(path) as items:
        return [entry for entry in map(_entry, items) if entry]


def search(path, text, filterName, isCancelled):
    """Matching files and folders below the folder. Returns (entries, whether there were more)."""
    found, folders = [], collections.deque([path])
    while folders and not isCancelled():
        try:
            entries = readFolder(folders.popleft())
        except OSError:
            continue
        folders.extend(entry.path for entry in entries if entry.isFolder and not entry.isLink)  # Links can lead in circles
        found.extend(arrange(entries, filterName, text, "name", False))
        if len(found) > SEARCH_LIMIT:
            return found[:SEARCH_LIMIT], True
    return found, False
