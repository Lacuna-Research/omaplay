# Roadmap

Open items for Omaspot, as of 0.2.0.

## Check what is left untested

Verified on 2026-12-21 on lennarchy, with the Spotify app closed: sign-in, search
and typed search on Soloist; `/vol` (absolute and relative), `/mute` (both ways),
`/next`, `/prev`, `/pause`, `/play`, `/toggle`, `/shuffle`, `/repeat` (full cycle);
`/soloist`; and the live now-playing line. Not yet checked:

- with the Spotify app playing and Soloist idle, player commands go to the app,
- a middle click on the icon plays and pauses,
- after a logout and login, the service starts Soloist and the pairing holds.

Player commands to a Soloist that isn't the active device (another device is
playing, the app is closed) go to Soloist without making it active, and only `play`
activates it. Decide from use whether they should follow the phone instead.

Search picks the right result for the 12 queries in the ranking tests' history
(albums, songs, artists, "artist + album"). A bare word that is both a song and an
album, such as `nevermind`, stays ambiguous: add the artist, or use `/album`.

## More commands

Each is one Web API call on top of the sign-in. Add them when you miss them:

- `/like`: save the playing track (`PUT /me/library`, scope `user-library-modify`).
- `/queue <text>`: add the best track to the queue (`POST /me/player/queue`).
- `/device <name>`: move playback to another device (`PUT /me/player`).
- History: Up on an empty line recalls earlier lines.

A new scope means signing in again once.

## Translations

`i18n/` has only `en.json`. Add a catalog per language, named by Omarchy's language
codes (`$OMARCHY_PATH/default/i18n/locales.json` lists all 50). Keep the `%1`
placeholders, the command names and the redirect URI as they are.

## Publish

Before listing it on omarchyplugins.com: check that `omarchy plugin add` keeps
`bin/omaspot` executable, add a screenshot, and check the name and icon against
Spotify's [Developer Terms](https://developer.spotify.com/terms).
