# Omaspot

Spotify from the keyboard, for the Omarchy bar. Press a key, type one line, press
Return:

```
/next                       skip the track
/vol 40                     set the volume
alice in chains unplugged   play the best match: here, the album
```

There is no window. A Spotify icon sits in the bar, and the line drops down from it.
Music plays on [Spotify Soloist](https://developer.spotify.com/personal/documentation/soloist),
Spotify's official headless player, so the Spotify app can stay closed. Without
Soloist, Omaspot drives the Spotify app instead.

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
| `/cast`, `/cast living room` | Move playback to another Spotify Connect device |
| `/login`, `/logout`, `/account` | Spotify sign-in |
| `/soloist`, `/soloist setup`, `/soloist update` | Soloist's state, first setup, new build |

Type `/` for the list. Up and Down pick a command, Tab completes it, Escape closes.
Middle-click the icon to play or pause.

## Which player it uses

Player commands go to Soloist while it is the active Spotify device, else to the
Spotify app if it is open, else to whatever device Spotify is playing on, such as a
receiver you cast to. With nothing playing anywhere, `/play` starts Soloist. A search
plays on Soloist first. If Soloist isn't installed or paired, it plays on the Spotify
app, and opens the app if it is closed.

Soloist takes commands through `soloist ctl` and the app over MPRIS, with no sign-in.
Search, `/cast` and commands to other devices go through the Spotify Web API, so they
need the sign-in. So does `/repeat` on the app, which ignores repeat changes over
MPRIS.

## Cast

`/cast` lists the Spotify Connect devices Spotify sees, with this computer's Soloist
first. Type to filter, Up and Down to pick, Return to move playback there; Escape
goes back. `/cast living room` casts at once when one device matches. Some receivers
report no name; they show as "Unnamed receiver" with the start of their code. A
device shows only while it is online: open Spotify on a phone, or wake a speaker,
to make it appear. Google Cast and AirPlay are not Spotify Connect and don't show.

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

## Set up Soloist

You need a Spotify Premium account. Type `/soloist setup`. A terminal opens and:

1. downloads the Soloist build for this computer from Spotify,
2. asks for a Soloist API key: generate one at the
   [Soloist API key page](https://developer.spotify.com/dashboard/soloist) and paste it.
   Soloist reads it without showing it and stores it itself, in `~/.local/share/soloist`,
3. installs and starts `omaspot-soloist.service`, a systemd user service that starts
   Soloist when you log in,
4. waits while you pair it once: on your phone, on the same network, open Spotify, tap
   the devices icon and pick "*hostname* Soloist".

Spotify stops each Soloist build working 90 days after it was built, and does not
allow anyone to pass builds on, so no package can update it. Two weeks before the end
Omaspot warns you when you open it: type `/soloist update`. Omaspot never updates
Soloist on its own, because that would run a newly downloaded program without you
asking.

Soloist's files: the program in `~/.local/share/omaspot/soloist/`, its key and pairing
in `~/.local/share/soloist/`, the service in
`~/.config/systemd/user/omaspot-soloist.service`. To remove it:
`systemctl --user disable --now omaspot-soloist`, then trash those three.

## How search picks a match

Omaspot asks Spotify for the top five tracks, albums, artists and playlists, then
scores each by how many of your words its title and artist cover. Title words you
did not type count a little against it. An artist whose name is your whole query
wins, so `alice in chains` plays the artist and `alice in chains unplugged` plays the
album. Albums, artists and playlists play from the start; a single track plays, and
Spotify carries on with similar songs.

Without Soloist, it plays on the device Spotify is already using. If none is active,
it picks the Spotify app on this computer, and starts the app if it isn't running.

## Development

```bash
python3 -m unittest discover -s tests   # the helper, bin/omaspot
node --test tests/                      # the command parser, Commands.js
omarchy plugin validate .
omarchy agent look plugin .
```

`bin/omaspot` is the only part that talks to the network or runs Soloist. It uses Python's standard
library, so there is nothing to install. The panel runs it with an argument list,
never through a shell.
