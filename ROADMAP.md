# Roadmap

Open items for Omaspot, as of 0.1.0.

## Sign in and play the first search

The sign-in flow and search have only run against a faked Spotify in the tests.
Create the developer app (README, "Sign in to Spotify"), type `/login <client ID>`,
then check that:

- `alice in chains unplugged` plays the album, and `alice in chains` the artist,
- a search with Spotify closed starts the app and plays on it,
- `/repeat` steps off → all → track,
- `/account` shows about 182 days.

Tune `score()` in `bin/omaspot` on real results if a common query picks the wrong
kind.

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
