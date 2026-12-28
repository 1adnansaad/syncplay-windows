# Room window and player overlay (Windows)

On Windows, joining a room opens a single window: a media browser on the left, the room (people, Ready button, chat) on
the right. The video stays in your own player. Startup, server and room selection, the command line, macOS and Linux
work as before.

## Using it

- **Load a file:** double-click it. It opens paused and only for you. Nobody else is asked to find it, and the shared
  playlist does not change. If the room is already playing, press Play to join in at the room's position.
- **Shared playlist:** right-click a file and choose *Add to shared playlist*, or drag it to the *Playlist* tab.
- **Long file names** in the list of people scroll, unless animation effects are off in the settings of Windows.
- **Ready:** the large button. Loading another file withdraws it.
- **Closing the player** does not leave the room. The controls below the media browser are replaced by a button which launches
  it again, with the file it had and where the room is. Opening a file launches it too. If nobody else is in the room, the
  room is paused meanwhile. To leave, close the Syncplay window.
- **Catching up with somebody:** right-click them, in the list or in the overlay, and choose *Sync to …* or *Sync to … and
  play*. This is a seek like any other, so the whole room goes there.
- **Everything else** (streams, seeking, offsets, operator rooms, media directories, help): the **…** menu.
- **Technical messages** are in the *Log* tab, not in the chat.
- Narrow windows show one side at a time, with *Media* and *Room* buttons to switch.

### Time differences

The time beside each name is that person's position compared to yours: `-00:05` is five seconds behind you, `+00:12` is
twelve seconds ahead. Green is up to 1 second, amber up to 5, red above that. A dash means it is not known.

### Overlay

Status is shown at the top right of the screen the player is on, and chat at the bottom left. It keeps the same place
whatever the size of the player, and is covered by whatever covers the player. The status lists the other people and their
time difference. A hint at the top left shows the key which lists the shortcuts. The overlay stays while paused, typing
or reconnecting; otherwise it is shown for 3 seconds (10 with the list, which closes with it) and then fades. When paused in fullscreen the chat box is always there:
click it or press Alt+C to write. Mouse clicks go through to the player, except on the status, where people have a menu.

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
| Alt+K | Show or hide the list of shortcuts at the top left of the overlay |

They only work while the player or Syncplay is in front, because other programs use some of the same keys. Shortcuts of Windows,
like Alt+Tab, cannot be chosen. This, the keys, the
fade times, *pause when the connection is lost* and *share my playback position* are under the gear button. A hidden
window can always be brought back with the Syncplay icon beside the clock.

### Losing the connection

The player carries on, and Syncplay reconnects by itself. If the server was restarted, the room comes back paused at your
position instead of at the beginning. You have to press Ready again unless the room is still playing.

## Servers

Exact time differences need a server with the `userPositions` feature, which is part of `syncplayServer.py` in this
version. Restart the server with it to upgrade; there is nothing to configure. Older clients can use upgraded servers and are
shown with a dash.

With other servers, including the public ones, time differences are worked out on your PC from the state of the room, which
every server sends once a second anyway. No additional requests are made. The state names whoever is furthest behind, so that
time difference is exact. For the others it is an estimate: where they last were, assuming they kept playing. A dash means
that nothing is known about somebody yet.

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
