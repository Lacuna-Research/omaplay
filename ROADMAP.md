# Roadmap

Open items for Omaplay, as of 1.2.0.

## Check what is left untested

Checked by hand on 2026-12-21, with the Spotify app closed:
- sign-in, search and typed search on Soloist;
- every player command;
- `/cast` to Soloist and to a receiver, and control of the receiver;
- `/soloist`, the now-playing line, and Up for history.

Not yet checked by hand:

- with the Spotify app playing and Soloist idle, player commands go to the app,
- a middle click on the icon plays and pauses,
- `/queue` on Soloist and on a receiver,
- `/login` with no client ID opens the dashboard (a fresh install),
- after a logout and login, the service starts Soloist and the pairing holds.
- the setup guide on a fresh install: each page's Enter, a mistyped Client ID, and the
  guide picking up again after the browser sign-in,
- the guide's pages in a right-to-left language, where Left and Right swap.

## More commands

- `/like`: save the playing track (`PUT /me/library`, scope `user-library-modify`).
  A new scope means every user signs in again once.

## Translations

`i18n/` has all 50 Omarchy languages, written by machine. Corrections from native
speakers are welcome; `node --test tests/` checks a catalog's keys, placeholders,
plural forms and the commands it must keep.
