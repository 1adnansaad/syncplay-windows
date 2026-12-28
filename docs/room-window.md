# Room window and player overlay (Windows)

On Windows, joining a room opens a single window: a media browser on the left, the room (people, Ready button, chat) on
the right. The video stays in your own player. Startup, server and room selection, the command line, macOS and Linux
work as before.

## Using it

- **Load a file:** double-click it. It opens paused and only for you. Nobody else is asked to find it, and the shared
  playlist does not change. If the room is already playing, press Play to join in at the room's position.
- **Shared playlist:** right-click a file and choose *Add to shared playlist*, or drag it to the *Playlist* tab.
- **Ready:** the large button. Loading another file withdraws it.
- **Everything else** (streams, seeking, offsets, operator rooms, media directories, help): the **…** menu.
- **Technical messages** are in the *Log* tab, not in the chat.
- Narrow windows show one side at a time, with *Media* and *Room* buttons to switch.

### Time differences

The time beside each name is that person's position compared to yours: `-00:05` is five seconds behind you, `+00:12` is
twelve seconds ahead. Green is up to 1 second, amber up to 5, red above that. A dash means it is not known.

### Overlay

Status is shown at the top right of the screen the player is on, and chat at the bottom left. It keeps the same place
whatever the size of the player, and is covered by whatever covers the player. It stays while paused, typing or
reconnecting; otherwise it is shown for 3 seconds and fades over 2. When paused in fullscreen the chat box is always there:
click it or press Alt+C to write. Mouse clicks go through everything else to the player.

The panels use the acrylic glass of Windows 11 (22H2 or later). Elsewhere they are plain dark.

### Shortcuts

| Keys | Action |
|---|---|
| Alt+O | Turn the overlay on or off |
| Alt+T | Show the overlay for a moment |
| Alt+C | Chat on top of the player (Enter sends, Escape closes) |
| Alt+R | Reconnect now |
| Alt+Y | Ready or not ready |
| Alt+S | Show or hide the window |

They only work while the player or Syncplay is in front, because other programs use some of the same keys. Shortcuts of Windows,
like Alt+Tab, cannot be chosen. This, the keys, the
fade times, *pause when the connection is lost* and *share my playback position* are under the gear button. A hidden
window can always be brought back with the Syncplay icon beside the clock.

### Losing the connection

The player carries on, and Syncplay reconnects by itself. If the server was restarted, the room comes back paused at your
position instead of at the beginning. You have to press Ready again unless the room is still playing.

## Servers

Individual time differences need a server with the `userPositions` feature, which is part of `syncplayServer.py` in this
version. Restart the server with it to upgrade; there is nothing to configure. With older servers, including public ones
until they are upgraded, everything else works, people are shown with a dash, and *You vs room* compares you with the room.
Older clients can use upgraded servers and are shown with a dash.

The extension: both sides list `userPositions` in the features of `Hello`. The client adds
`"userPosition": {"position": seconds, "paused": bool}` to the `State` messages it sends anyway. The server adds
`"userPositions": {name: {"position", "paused", "age"}}` to its `State` messages, only for people in the same room and only
to clients which know the feature. Samples expire after 5 seconds. No file names or paths are part of this.

## Limits

- An overlay cannot be shown over exclusive fullscreen. VLC's normal fullscreen is not exclusive and works.
- The volume slider is only available for VLC.
- The overlay for mpv, mpv.net and MPC is written but has not been tried. If their window is not found, messages
  appear in the player as before.

## To do

- Try the overlay, loading paused and chat with mpv, mpv.net and MPC-HC/BE. Add the volume for mpv.
- Translate the new texts. Other languages show them in English.

## Building

Double-click one of these in the main folder. The first time needs an internet connection and takes a few minutes longer.
Nothing is installed; Python and NSIS are kept in `build\tools`. The result is put in `dist`.

- **`Build Portable.bat`** makes a zip. Unpack it anywhere, such as a USB stick, and start `Syncplay.exe`. The settings are
  kept in the same folder. It runs on 64-bit Windows 10 and 11 without installing anything but a player.
- **`Build Setup.bat`** makes the installer.

## Tests

`python -m unittest discover -s tests -t .` runs real clients against a real server in memory. The tests of the window
use Qt without a screen and only run on Windows.
