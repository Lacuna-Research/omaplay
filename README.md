# Omaspot

Spotify from the keyboard, for the Omarchy bar. Press a key, type one line, press
Return:

```
/next                       skip the track
/vol 40                     set the volume
alice in chains unplugged   play the best match: here, the album
```

There is no window. A Spotify icon sits in the bar, and the line drops down from it.

## Commands

| Command | Does |
| --- | --- |
| `/play`, `/pause`, `/toggle` | Play, pause, or switch between them |
| `/next` (`/skip`), `/prev` (`/back`) | Next or previous track |
| `/mute`, `/unmute` | `/mute` switches mute on and off |
| `/vol 40`, `/vol +10`, `/vol -10` | Volume, 0 to 100 |
| `/shuffle`, `/shuffle on`, `/shuffle off` | Shuffle |
| `/repeat`, `/repeat off \| all \| track` | Repeat; with no word it steps off → all → track |
| *any text* | Search Spotify and play the best match |
| `/track`, `/album`, `/artist`, `/playlist` *text* | Search for that kind only |
| `/login`, `/logout`, `/account` | Spotify sign-in |

Type `/` for the list. Up and Down pick a command, Tab completes it, Escape closes.
Middle-click the icon to play or pause.

Commands that only work the Spotify app (play, pause, next, previous, mute, volume,
shuffle) need no sign-in: they go to the app over MPRIS. Search and `/repeat` use the
Spotify Web API, which needs a sign-in and Spotify Premium.

## Install

1. Clone the repo and link it into Omarchy's plugin folder:

   ```bash
   git clone https://github.com/Lacuna-Research/omaspot ~/dev/omarchy-plugins/omaspot
   ln -s ~/dev/omarchy-plugins/omaspot ~/.config/omarchy/plugins/lacuna.omaspot
   omarchy bar put lacuna.omaspot --section right
   ```

2. Bind a key to open it. In `~/.config/hypr/bindings.lua`:

   ```lua
   o.rebind("SUPER + SHIFT + S", "Omaspot", { panel = "lacuna.omaspot" })
   ```

   `rebind` because Omarchy binds Super+Shift+S to Google Maps. Any free key works
   with `o.bind`.

## Sign in to Spotify

Search needs your own Spotify app, because Spotify gives each developer their own
quota. You need a Spotify Premium account.

1. Open the [Spotify developer dashboard](https://developer.spotify.com/dashboard)
   and create an app. Any name works.
2. Under **Redirect URIs**, add `http://127.0.0.1:8974/callback`.
3. Under **APIs used**, tick **Web API**. Save.
4. Copy the app's **Client ID**. In Omaspot, type `/login <client ID>`.
5. Approve the request in the browser tab that opens.

Omaspot saves the client ID in `~/.config/omaspot/config.json` and the sign-in in
`~/.local/state/omaspot/token.json` (readable only by you). It never needs the app's
client secret. Spotify ends a sign-in after six months: when search asks you to sign
in again, type `/login`. `/account` shows how many days are left.

## How search picks a match

Omaspot asks Spotify for the top five tracks, albums, artists and playlists, then
scores each by how many of your words its title and artist cover. Title words you
did not type count a little against it. An artist whose name is your whole query
wins, so `alice in chains` plays the artist and `alice in chains unplugged` plays the
album. Albums, artists and playlists play from the start; a single track plays, and
Spotify carries on with similar songs.

It plays on the device Spotify is already using. If none is active, it picks the
Spotify app on this computer, and starts the app if it isn't running.

## Development

```bash
python3 -m unittest discover -s tests   # the helper, bin/omaspot
node --test tests/                      # the command parser, Commands.js
omarchy plugin validate .
omarchy agent look plugin .
```

`bin/omaspot` is the only part that talks to the network. It uses Python's standard
library, so there is nothing to install. The panel runs it with an argument list,
never through a shell.
