# Omaplay

Spotify from the keyboard, for the Omarchy bar. Press a key, type one line, and press
Return:

```
/next                       skip the track
/vol 40                     set the volume
alice in chains unplugged   play the best match: here, the album
```

There is no window. A Spotify icon sits in the bar, and the line drops down from it.
Music plays on [Spotify Soloist](https://developer.spotify.com/personal/documentation/soloist),
Spotify's official headless player, so the Spotify app can stay closed. Without
Soloist, Omaplay drives the Spotify app instead.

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
| `/queue` *text* (`/q`) | Add the best-matching song to play next |
| `/like` | Save the song playing to your Liked Songs |
| `/browse`, `/browse alice` (`/library`) | Browse your playlists, albums, Liked Songs and artists |
| `/cast`, `/cast living room` | Move playback to another Spotify Connect device, and keep playing there |
| `/login`, `/logout`, `/account` | Spotify sign-in |
| `/soloist`, `/soloist setup`, `/soloist update` | Soloist's state, first setup, new build |
| `/welcome` (`/help`) | The setup guide |

Type `/` for the list. Up and Down pick a command, Tab completes it, and Escape
closes. On an empty line, Up recalls what you typed earlier. Middle-click the icon to
play or pause.

Omaplay follows the language picked in Omarchy's settings, in all 50 of Omarchy's
languages. The translations were made by machine; corrections are welcome.

## Which player it uses

Player commands go to Soloist while it is the active Spotify device, else to the
Spotify app if it is open, else to whatever device Spotify is playing on, such as a
receiver you cast to. With nothing playing anywhere, `/play` starts the device you
cast to last, else Soloist. A search plays on the device you cast to last, then on
Soloist. If Soloist isn't installed or paired, it plays on the Spotify app, and opens
the app if it is closed.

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

The device you cast to stays your player: new songs and `/play` go to it, even after
playback stops. When it doesn't answer, because it is off or asleep, the song plays
here and a notification says so; it stays chosen for next time. To go back to
Soloist, cast to Soloist.

## Browse

`/browse` lists your library: Liked Songs, then your playlists, saved albums and
followed artists. Type to filter; every word must appear in the name or the artist.

- **Enter** opens the selected item: a playlist, album or Liked Songs shows its songs,
  an artist their albums. Enter on a song plays from that song on.
- **Shift+Enter** plays the selected item at once.
- **Backspace** on an empty filter goes back up; **Escape** closes the panel.

`/browse` opens at once from a copy of your library saved last time, and asks Spotify
again in the background; the list updates in place when the answer comes. Spotify
offers no list of changes, so the library is read whole each time, but only when you
open `/browse`. Inside it, albums never change, and a playlist is loaded again only
when its snapshot (which changes with its songs) does; Liked Songs and an artist's
albums are checked again each time. The copies are in `~/.cache/omaplay/` (readable
only by you), with the 100 most recently opened items; `/logout` deletes them.

Music plays where a search would: the device you cast to, else Soloist, else the
Spotify app. The list holds up to 1000 of each kind, and up to 500 songs inside an
item. Spotify lets apps open your own and other users' playlists, but not some of
its own; Shift+Enter still plays those.

Browsing needs permission to read your library, which sign-ins from before Omaplay
1.1 lack, and `/like` needs permission to save to it, which sign-ins from before 1.3
lack. Either command says so: type `/login` once more and approve in the browser.

## Install

```bash
omarchy plugin add https://github.com/Lacuna-Research/omaplay --enable
```

Then bind a key to open it. Add this line to `~/.config/hypr/bindings.lua`:

```lua
o.rebind("SUPER + SHIFT + S", "Omaplay", { panel = "lacuna.omaplay" })
```

The line uses `rebind` because Omarchy binds Super+Shift+S to Google Maps. To keep
that, pick a free key and use `o.bind` instead.

Omaplay needs:

- a Spotify Premium account;
- your own Spotify developer app, made once (see below);
- Python 3.12 or newer, `xdg-open` and `notify-send`. All three come with Omarchy.

Soloist, the player that lets the Spotify app stay closed, is optional. Without it,
Omaplay controls the Spotify app.

## Setup guide

The first time you open Omaplay, a short guide opens in the panel. It explains each
part of the setup below, and Enter does each step: it opens Spotify's dashboard, takes
the Client ID you paste, signs in, opens Soloist's download page, and starts Soloist's
setup. Left and Right move between its pages, and Escape closes it. Soloist's steps
can be skipped. Type `/welcome` to open it again; it starts at the first step not
done yet.

## Sign in to Spotify

Search needs your own Spotify app, because Spotify gives each developer their own
quota. You need a Spotify Premium account.

1. Type `/login`. It opens the
   [Spotify developer dashboard](https://developer.spotify.com/dashboard). Create an
   app there. Any name works that doesn't include "Spotify".
2. Under **Redirect URIs**, add `http://127.0.0.1:8974/callback`.
3. Under **APIs used**, tick **Web API**. Save.
4. Copy the app's **Client ID**. In Omaplay, type `/login <client ID>`.
5. Approve the request in the browser tab that opens.

Omaplay saves the client ID in `~/.config/omaplay/config.json` and the sign-in in
`~/.local/state/omaplay/token.json` (readable only by you). It never needs the app's
client secret. Spotify ends a sign-in after six months: when search asks you to sign
in again, type `/login`. `/account` shows how many days are left.

## Set up Soloist

You need a Spotify Premium account. Omaplay doesn't install Soloist: you do, once.

1. Download the Linux build for this computer, such as `soloist_release_x86_64.tar.gz`,
   from [Spotify's Soloist download page](https://developer.spotify.com/personal/documentation/soloist/reference/downloads-and-updates).
2. Put its `soloist` program on your PATH:

   ```bash
   tar -xzf ~/Downloads/soloist_release_x86_64.tar.gz -C ~/.local/bin soloist
   ```

3. Type `/soloist setup`. A terminal opens and:
   - asks for a Soloist API key: generate one at the
     [Soloist API key page](https://developer.spotify.com/dashboard/soloist) and paste
     it. Soloist reads it without showing it and stores it itself, in
     `~/.local/share/soloist`,
   - writes and starts `omaplay-soloist.service`, a systemd user service that starts
     Soloist when you log in,
   - waits while you pair it once: on your phone, on the same network, open Spotify,
     tap the devices icon and pick "*hostname* Soloist".

Omaplay runs the `soloist` on your PATH and nothing else. Spotify asks that each user
get Soloist from that page, and publishes no checksum that would let a program check a
download, so Omaplay never downloads, unpacks or replaces it.

The service file starts with a line saying Omaplay wrote it, with a checksum of the
lines after it. `/soloist setup` replaces the file only while those lines are unchanged:
once you edit it, setup leaves it alone and says so.

Spotify stops each Soloist build working 90 days after it was built. Two weeks before
the end, Omaplay warns you when you open it: type `/soloist update`. It opens the
download page; download the new build and replace your `soloist` with its one, then
type `/soloist update` again, and Omaplay restarts Soloist on the new build.

Soloist's files: the program where you put it, its key and pairing in
`~/.local/share/soloist/`, the service in
`~/.config/systemd/user/omaplay-soloist.service`. To remove it:
`systemctl --user disable --now omaplay-soloist`, trash those three, then run
`systemctl --user daemon-reload`.

## Remove

1. Type `/logout` to delete the sign-in.
2. If you set up Soloist, remove it as described above.
3. Remove the plugin, then trash its settings:

   ```bash
   omarchy plugin remove lacuna.omaplay
   trash ~/.config/omaplay ~/.local/state/omaplay
   ```

4. Delete the key binding line from `~/.config/hypr/bindings.lua`.
5. Optionally, delete your app in the
   [Spotify developer dashboard](https://developer.spotify.com/dashboard).

## How search picks a match

Omaplay asks Spotify for the top five tracks, albums, artists and playlists, then
scores each by how many of your words its title and artist cover. Title words you
did not type count a little against it, but an edition such as "(2022 Remaster)"
doesn't. Spotify's top artist wins when its name is your whole query, so
`alice in chains` plays the artist and `alice in chains unplugged` plays the album.
On a tie, a song beats an album of the same name. A word that is both, such as
`nevermind`, can go either way: add the artist, or use `/album`. Albums, artists and playlists play from the start; a single track plays, and
Spotify carries on with similar songs.

Without Soloist, it plays on the device Spotify is already using. If none is active,
it picks the Spotify app on this computer, and starts the app if it isn't running.

## Development

```bash
python3 -m unittest discover -s tests   # the helper, bin/omaplay
node --test tests/                      # the command parser, Commands.js
omarchy plugin validate .
omarchy agent look plugin .
```

`bin/omaplay` is the only part that talks to the network or runs Soloist. It uses
Python's standard library, so there is nothing to install. The panel runs it with an
argument list. The one exception is `/soloist setup`, which runs it in a terminal
through Omarchy's terminal launcher, with the path quoted.

## License

MIT. Omaplay is not affiliated with or endorsed by Spotify. Spotify and Soloist are
trademarks of Spotify AB.
