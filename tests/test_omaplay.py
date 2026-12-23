"""Tests for bin/omaplay. The network is faked at omaplay.request; files go to a
throwaway XDG directory. Run: python3 -m unittest discover -s tests"""

import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "bin" / "omaplay"
loader = importlib.machinery.SourceFileLoader("omaplay", str(SCRIPT))
spec = importlib.util.spec_from_loader("omaplay", loader)
omaplay = importlib.util.module_from_spec(spec)
loader.exec_module(omaplay)

CLIENT_ID = "0123456789abcdef0123456789abcdef"


def artist(name, uri="spotify:artist:a"):
    return {"name": name, "uri": uri}


def album(name, by, uri):
    return {"name": name, "uri": uri, "artists": [artist(by)]}


def track(name, by, uri):
    return {"name": name, "uri": uri, "artists": [artist(by)]}


# The shape /v1/search returns, cut down to the fields omaplay reads.
AIC_RESULTS = {
    "tracks": {"items": [
        track("Nutshell - Live at MTV Unplugged, Majestic Theatre, Brooklyn, NY - April 1996", "Alice In Chains", "spotify:track:t1"),
        track("Down in a Hole - Live at MTV Unplugged", "Alice In Chains", "spotify:track:t2"),
    ]},
    "albums": {"items": [
        album("Unplugged", "Alice In Chains", "spotify:album:unplugged"),
        album("Alice In Chains", "Alice In Chains", "spotify:album:self"),
    ]},
    "artists": {"items": [artist("Alice In Chains", "spotify:artist:aic")]},
    "playlists": {"items": [None, {"name": "Alice in Chains Unplugged Vibes", "uri": "spotify:playlist:p", "owner": {"display_name": "someone"}}]},
}


class TempState(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.env = {"XDG_CONFIG_HOME": os.path.join(self.dir.name, "config"),
                    "XDG_STATE_HOME": os.path.join(self.dir.name, "state"),
                    "XDG_DATA_HOME": os.path.join(self.dir.name, "data"),
                    "XDG_CACHE_HOME": os.path.join(self.dir.name, "cache"),
                    "PATH": os.path.join(self.dir.name, "bin") + os.pathsep + "/usr/bin:/bin"}
        saved = {k: os.environ.get(k) for k in self.env}
        os.environ.update(self.env)
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v) for k, v in saved.items()])
        for name in ("request", "run_command"):
            real = getattr(omaplay, name)
            self.addCleanup(setattr, omaplay, name, real)
        real_sleep = omaplay.time.sleep
        omaplay.time.sleep = lambda seconds: None
        self.addCleanup(setattr, omaplay.time, "sleep", real_sleep)
        self.calls = []
        self.commands = []
        # No Soloist unless a test installs one, and no real programs run.
        self.fake_commands(lambda argv: (0, "", ""))

    def fake(self, handler):
        def request(method, url, form=None, body=None, token=None):
            self.calls.append((method, url, form, body))
            return handler(method, url, form, body)
        omaplay.request = request

    def fake_commands(self, handler):
        def run_command(argv, timeout=20):
            self.commands.append(list(argv))
            return handler(list(argv))
        omaplay.run_command = run_command

    def fake_clock(self):
        """Sleeping moves a fake clock, so waits end at once but in order."""
        clock = [1_000_000.0]
        real_time, real_sleep = omaplay.time.time, omaplay.time.sleep
        omaplay.time.time = lambda: clock[0]
        omaplay.time.sleep = lambda seconds: clock.__setitem__(0, clock[0] + seconds)
        self.addCleanup(setattr, omaplay.time, "time", real_time)
        self.addCleanup(setattr, omaplay.time, "sleep", real_sleep)
        return clock

    def install_fake_soloist(self, epoch=1797854471):
        """A soloist on PATH, as the user puts it there, that prints its build."""
        path = Path(self.dir.name, "bin", "soloist")
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"#!/bin/sh\necho 'soloist 2.1.1.2 build {epoch} (linux/x86_64)'\n")
        path.chmod(0o755)
        return str(path)

    def ctl_calls(self):
        return [c[2:] for c in self.commands if c[1:2] == ["ctl"]]

    def write_token(self, **fields):
        token = {"access_token": "old", "refresh_token": "r1", "expires_at": 0, "authorized_at": 1000}
        token.update(fields)
        omaplay.write_private_json(omaplay.token_path(), token)
        omaplay.write_private_json(omaplay.config_path(), {"client_id": CLIENT_ID})


class Ranking(unittest.TestCase):
    def test_album_wins_for_artist_plus_album_words(self):
        kind, item = omaplay.best_match(AIC_RESULTS, "Alice in Chains unplugged", omaplay.TYPES)
        self.assertEqual((kind, item["uri"]), ("album", "spotify:album:unplugged"))

    def test_artist_wins_when_query_is_the_artist_name(self):
        kind, item = omaplay.best_match(AIC_RESULTS, "alice in chains", omaplay.TYPES)
        self.assertEqual((kind, item["uri"]), ("artist", "spotify:artist:aic"))

    def test_edition_suffix_does_not_count_against_a_title(self):
        # Spotify's real top two albums for "dirt", 2026-12-21.
        results = {"albums": {"items": [
            album("Dirt (2022 Remaster)", "Alice In Chains", "spotify:album:aic"),
            album("Dirt", "Lester", "spotify:album:lester"),
        ]}}
        _, item = omaplay.best_match(results, "dirt", ("album",))
        self.assertEqual(item["uri"], "spotify:album:aic")

    def test_artist_bonus_goes_only_to_spotifys_top_artist(self):
        # Cut down from Spotify's real results for "the dark side of the moon".
        results = {
            "tracks": {"items": [track("Brain Damage", "Pink Floyd", "spotify:track:bd")]},
            "albums": {"items": [album("The Dark Side of the Moon", "Pink Floyd", "spotify:album:dsotm")]},
            "artists": {"items": [artist("Pink Floyd", "spotify:artist:pf"),
                                  artist("The Dark Side of the Moon", "spotify:artist:cover")]},
        }
        kind, item = omaplay.best_match(results, "the dark side of the moon", omaplay.TYPES)
        self.assertEqual((kind, item["uri"]), ("album", "spotify:album:dsotm"))

    def test_song_title_means_the_song_over_an_album_of_that_name(self):
        # Spotify's real top results for "bohemian rhapsody".
        results = {
            "tracks": {"items": [track("Bohemian Rhapsody - Remastered 2011", "Queen", "spotify:track:br")]},
            "albums": {"items": [album("Bohemian Rhapsody (The Original Soundtrack)", "Queen", "spotify:album:ost")]},
        }
        kind, item = omaplay.best_match(results, "bohemian rhapsody", omaplay.TYPES)
        self.assertEqual((kind, item["uri"]), ("track", "spotify:track:br"))

    def test_accents_and_case_do_not_matter(self):
        results = {"tracks": {"items": [track("Café del Mar", "Energy 52", "spotify:track:c")]}}
        _, item = omaplay.best_match(results, "CAFE DEL MAR", ("track",))
        self.assertEqual(item["uri"], "spotify:track:c")

    def test_null_items_and_empty_results_give_no_match(self):
        self.assertIsNone(omaplay.best_match({"playlists": {"items": [None]}}, "x", ("playlist",)))
        self.assertIsNone(omaplay.best_match({}, "x", omaplay.TYPES))


class Devices(unittest.TestCase):
    def test_active_device_wins(self):
        devices = [{"id": "a", "name": "lennarchy", "type": "Computer"},
                   {"id": "b", "name": "Phone", "type": "Smartphone", "is_active": True}]
        self.assertEqual(omaplay.pick_device(devices, "lennarchy")["id"], "b")

    def test_this_computer_beats_another_computer(self):
        devices = [{"id": "a", "name": "work-mac", "type": "Computer"},
                   {"id": "b", "name": "Lennarchy", "type": "Computer"}]
        self.assertEqual(omaplay.pick_device(devices, "lennarchy")["id"], "b")

    def test_restricted_and_idless_devices_are_skipped(self):
        devices = [{"id": "a", "type": "Computer", "is_restricted": True, "is_active": True},
                   {"name": "no id", "type": "Computer"}]
        self.assertIsNone(omaplay.pick_device(devices, "lennarchy"))


class Tokens(TempState):
    def test_expired_sign_in_asks_for_login_and_forgets_token(self):
        self.write_token()
        self.fake(lambda *a: (400, {"error": "invalid_grant"}))
        with self.assertRaises(omaplay.Failure) as caught:
            omaplay.access_token()
        self.assertEqual(caught.exception.code, "login")
        self.assertFalse(os.path.exists(omaplay.token_path()))

    def test_refresh_keeps_refresh_token_and_sign_in_date(self):
        self.write_token()
        self.fake(lambda *a: (200, {"access_token": "new", "expires_in": 3600}))
        self.assertEqual(omaplay.access_token(), "new")
        saved = json.loads(Path(omaplay.token_path()).read_text())
        self.assertEqual((saved["refresh_token"], saved["authorized_at"]), ("r1", 1000))
        self.assertEqual(os.stat(omaplay.token_path()).st_mode & 0o777, 0o600)

    def test_fresh_token_is_used_without_a_request(self):
        self.write_token(access_token="still-good", expires_at=int(time.time()) + 600)
        self.fake(lambda *a: self.fail("no request expected"))
        self.assertEqual(omaplay.access_token(), "still-good")

    def test_login_without_a_client_id_opens_the_dashboard(self):
        opened = []
        real = omaplay.open_browser
        omaplay.open_browser = opened.append
        self.addCleanup(setattr, omaplay, "open_browser", real)
        self.fake(lambda *a: self.fail("no request expected"))
        self.assertEqual(omaplay.login(), {"ok": True, "dashboard": True})
        self.assertEqual(opened, [omaplay.DASHBOARD_URL])

    def test_search_before_any_setup_points_to_login_setup(self):
        with self.assertRaises(omaplay.Failure) as caught:
            omaplay.access_token()
        self.assertEqual(caught.exception.code, "client_id")

    def test_bad_client_id_is_refused_and_not_saved(self):
        with self.assertRaises(omaplay.Failure) as caught:
            omaplay.login("not-a-client-id")
        self.assertEqual(caught.exception.code, "bad_client_id")
        self.assertFalse(os.path.exists(omaplay.config_path()))


class Play(TempState):
    def test_plays_best_album_as_context_on_this_computer(self):
        self.write_token(access_token="tok", expires_at=int(time.time()) + 600)

        def handler(method, url, form, body):
            if url.startswith(omaplay.API + "/search?"):
                return 200, AIC_RESULTS
            if url == omaplay.API + "/me/player/devices":
                return 200, {"devices": [{"id": "dev1", "name": "elsewhere", "type": "Computer"}]}
            if url.startswith(omaplay.API + "/me/player/play?"):
                return 204, None
            self.fail(f"unexpected {method} {url}")

        self.fake(handler)
        result = omaplay.play("  Alice in Chains   unplugged ")
        self.assertEqual(result, {"ok": True, "type": "album", "title": "Unplugged", "by": "Alice In Chains", "player": "app"})
        method, url, _, body = self.calls[-1]
        self.assertEqual((method, body), ("PUT", {"context_uri": "spotify:album:unplugged"}))
        self.assertIn("device_id=dev1", url)
        self.assertIn("q=Alice+in+Chains+unplugged", self.calls[0][1])

    def test_type_restricts_search_and_track_plays_by_uri(self):
        self.write_token(access_token="tok", expires_at=int(time.time()) + 600)

        def handler(method, url, form, body):
            if "/search?" in url:
                return 200, AIC_RESULTS
            if url.endswith("/me/player/devices"):
                return 200, {"devices": [{"id": "d", "type": "Computer", "is_active": True}]}
            return 204, None

        self.fake(handler)
        result = omaplay.play("down in a hole", "track")
        self.assertEqual(result["type"], "track")
        self.assertIn("type=track&", self.calls[0][1])
        self.assertEqual(self.calls[-1][3], {"uris": ["spotify:track:t2"]})

    def test_premium_and_quota_errors_get_their_own_codes(self):
        self.assertEqual(omaplay.api_error(403, {"error": {"status": 403, "message": "x", "reason": "PREMIUM_REQUIRED"}}).code, "premium")
        self.assertEqual(omaplay.api_error(429, {"reason": "QUOTA_EXCEEDED"}).code, "quota")
        self.assertEqual(omaplay.api_error(429, None).code, "rate")
        self.assertEqual(omaplay.api_error(401, None).code, "login")


class Repeat(TempState):
    def test_no_mode_steps_from_current_state(self):
        self.write_token(access_token="tok", expires_at=int(time.time()) + 600)
        self.fake(lambda m, url, f, b: (200, {"repeat_state": "context"}) if m == "GET" else (204, None))
        self.assertEqual(omaplay.repeat(), {"ok": True, "repeat": "track"})
        self.assertTrue(self.calls[-1][1].endswith("/me/player/repeat?state=track"))

    def test_nothing_playing_is_a_device_error(self):
        self.write_token(access_token="tok", expires_at=int(time.time()) + 600)
        self.fake(lambda *a: (204, None))
        with self.assertRaises(omaplay.Failure) as caught:
            omaplay.repeat()
        self.assertEqual(caught.exception.code, "device")

    def test_set_mode_skips_the_state_read(self):
        self.write_token(access_token="tok", expires_at=int(time.time()) + 600)
        self.fake(lambda *a: (204, None))
        omaplay.repeat("off")
        self.assertEqual([c[0] for c in self.calls], ["PUT"])


VERSION = "soloist 2.1.1.2 build 1797854471 (20261221) (gf827bc67b2) (linux/x86_64)\n"
SEARCH_THEN_DEVICES = {
    "search": (200, AIC_RESULTS),
    "devices": (200, {"devices": [{"id": "app", "name": "lennarchy", "type": "Computer"}]}),
    "play": (204, None),
}


def web_api(method, url, form, body):
    if "/search?" in url:
        return SEARCH_THEN_DEVICES["search"]
    if url.endswith("/me/player/devices"):
        return SEARCH_THEN_DEVICES["devices"]
    return SEARCH_THEN_DEVICES["play"]


class Soloist(TempState):
    def setUp(self):
        super().setUp()
        self.write_token(access_token="tok", expires_at=int(time.time()) + 600)

    def test_build_date_comes_from_the_version_line(self):
        self.assertEqual(omaplay.build_epoch(VERSION), 1797854471)
        self.assertEqual(omaplay.build_epoch("soloist 2.1.1.2"), 0)
        self.assertEqual(omaplay.build_epoch(""), 0)

    def test_status_when_not_installed(self):
        self.assertEqual(omaplay.soloist_status(), {"ok": True, "installed": False})

    def test_status_gives_version_expiry_and_service_state(self):
        self.install_fake_soloist()
        self.fake_commands(lambda argv: (0, VERSION, "") if argv[-1] == "--version" else (3, "", ""))
        status = omaplay.soloist_status()
        self.assertEqual((status["version"], status["expires"], status["running"]),
                         ("2.1.1.2", 1797854471 + 90 * 86400, False))

    def test_search_plays_on_soloist_first(self):
        self.install_fake_soloist()
        self.fake(web_api)
        result = omaplay.play("alice in chains unplugged")
        self.assertEqual((result["player"], result["title"]), ("soloist", "Unplugged"))
        self.assertEqual(self.ctl_calls(), [["activate"], ["play", "spotify:album:unplugged"]])
        self.assertFalse(any("/me/player/play" in c[1] for c in self.calls))

    def test_unpaired_soloist_falls_back_to_the_app(self):
        self.install_fake_soloist()
        self.fake_commands(lambda argv: (3, "", "not logged in") if argv[1:] == ["ctl", "activate"] else (0, "", ""))
        self.fake(web_api)
        result = omaplay.play("alice in chains unplugged")
        self.assertEqual(result["player"], "app")
        self.assertNotIn(["systemctl", "--user", "start", omaplay.SOLOIST_UNIT], self.commands)
        self.assertEqual(self.calls[-1][3], {"context_uri": "spotify:album:unplugged"})

    def test_no_soloist_plays_on_the_app_without_running_anything(self):
        self.fake(web_api)
        self.assertEqual(omaplay.play("unplugged")["player"], "app")
        self.assertEqual(self.commands, [])

    def test_stopped_soloist_is_started_then_used(self):
        self.install_fake_soloist()
        answers = iter([2, 3, 0])  # not running; loading the session; ready
        self.fake_commands(lambda argv: (next(answers), "", "") if argv[1:] == ["ctl", "activate"] else (0, "", ""))
        self.assertTrue(omaplay.ensure_soloist())
        self.assertIn(["systemctl", "--user", "start", omaplay.SOLOIST_UNIT], self.commands)

    def test_ctl_validates_before_running(self):
        self.install_fake_soloist()
        for args in (["volume", "140"], ["volume", "-1"], ["repeat", "sometimes"], ["shuffle", "yes"],
                     ["play", "spotify:album:x; rm -rf ~"], ["seek", "10"], ["next", "now"], []):
            with self.subTest(args=args), self.assertRaises(omaplay.Failure) as caught:
                omaplay.soloist_control(args)
            self.assertEqual(caught.exception.code, "usage")
        self.assertEqual(self.commands, [])

    def test_ctl_maps_soloist_exit_codes(self):
        self.install_fake_soloist()
        for code, error in ((2, "soloist_down"), (3, "soloist_pair")):
            self.fake_commands(lambda argv, code=code: (code, "", "x"))
            with self.subTest(code=code), self.assertRaises(omaplay.Failure) as caught:
                omaplay.soloist_control(["next"])
            self.assertEqual(caught.exception.code, error)
        self.fake_commands(lambda argv: (0, "", ""))
        self.assertEqual(omaplay.soloist_control(["volume", "40"]), {"ok": True})
        self.assertEqual(self.ctl_calls()[-1], ["volume", "40"])

    def open_browser_calls(self):
        opened = []
        real = omaplay.open_browser
        omaplay.open_browser = opened.append
        self.addCleanup(setattr, omaplay, "open_browser", real)
        return opened

    def test_soloist_is_the_one_on_path(self):
        self.assertEqual(omaplay.soloist_path(), "")
        path = self.install_fake_soloist()
        self.assertEqual(omaplay.soloist_path(), path)

    def test_omaplay_never_installs_soloist(self):
        source = SCRIPT.read_text()
        for word in ("spotifycdn", "def fetch", "tarfile", "XDG_DOWNLOAD_DIR", "os.replace(fresh"):
            self.assertNotIn(word, source)

    def test_setup_without_soloist_opens_spotifys_page_and_installs_nothing(self):
        opened = self.open_browser_calls()
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(omaplay.Failure) as caught:
            omaplay.soloist_setup()
        self.assertEqual(caught.exception.code, "soloist_missing")
        self.assertEqual(opened, [omaplay.SOLOIST_PAGE])
        self.assertFalse(os.path.exists(omaplay.unit_path()))
        self.assertEqual(self.commands, [])

    def test_update_restarts_the_service_on_a_newer_build(self):
        omaplay.run_command = self.real_run_command
        self.install_fake_soloist(1797000000)
        omaplay.record_build()
        self.install_fake_soloist(1798000000)
        restarts = []
        omaplay.systemctl = lambda *args: restarts.append(args) or (0, "", "")
        self.addCleanup(setattr, omaplay, "systemctl", self.real_systemctl)
        opened = self.open_browser_calls()
        self.assertTrue(omaplay.soloist_update()["installed"])
        self.assertIn(("restart", omaplay.SOLOIST_UNIT), restarts)
        self.assertEqual(opened, [])
        self.assertEqual(omaplay.recorded_build(), 1798000000)

    def test_update_without_a_newer_build_opens_spotifys_page(self):
        omaplay.run_command = self.real_run_command
        path = self.install_fake_soloist(1798000000)
        omaplay.record_build()
        opened = self.open_browser_calls()
        self.assertEqual(omaplay.soloist_update(), {"ok": True, "download": True, "binary": path})
        self.assertEqual(opened, [omaplay.SOLOIST_PAGE])

    def test_update_without_soloist_says_so(self):
        with self.assertRaises(omaplay.Failure) as caught:
            omaplay.soloist_update()
        self.assertEqual(caught.exception.code, "soloist_missing")

    def test_unit_runs_this_build_and_stops_on_expiry(self):
        self.install_fake_soloist()
        omaplay.write_unit()
        unit = Path(omaplay.unit_path()).read_text()
        self.assertTrue(unit.startswith("# Written by Omaplay"))
        self.assertIn(f'ExecStart="{omaplay.soloist_path()}" --device-name "%H Soloist" --ws 127.0.0.1:0', unit)
        self.assertIn("RestartPreventExitStatus=10", unit)

    def test_unit_without_omaplays_mark_is_left_alone(self):
        self.install_fake_soloist()
        path = Path(omaplay.unit_path())
        path.parent.mkdir(parents=True)
        path.write_text("[Service]\nExecStart=/home/me/my-soloist --my-flags\n")
        with self.assertRaises(omaplay.Failure) as caught:
            omaplay.write_unit()
        self.assertEqual(caught.exception.code, "soloist_unit")
        self.assertEqual(path.read_text(), "[Service]\nExecStart=/home/me/my-soloist --my-flags\n")

    def test_unit_omaplay_wrote_is_replaced(self):
        self.install_fake_soloist()
        omaplay.write_unit()
        path = Path(omaplay.unit_path())
        moved = Path(self.dir.name, "bin2")
        moved.mkdir()
        Path(self.dir.name, "bin", "soloist").rename(moved / "soloist")
        os.environ["PATH"] = str(moved)
        omaplay.write_unit()
        self.assertEqual(path.read_text(), omaplay.unit_text())
        self.assertIn(str(moved / "soloist"), path.read_text())

    def test_unit_changed_after_omaplay_wrote_it_is_left_alone(self):
        self.install_fake_soloist()
        omaplay.write_unit()
        path = Path(omaplay.unit_path())
        edited = path.read_text().replace("RestartSec=5", "RestartSec=30\nNice=5")
        path.write_text(edited)
        with self.assertRaises(omaplay.Failure) as caught:
            omaplay.write_unit()
        self.assertEqual(caught.exception.code, "soloist_unit")
        self.assertEqual(path.read_text(), edited)

    def test_unit_with_only_its_bytes_changed_is_left_alone(self):
        self.install_fake_soloist()
        omaplay.write_unit()
        path = Path(omaplay.unit_path())
        original = path.read_bytes()
        digest = re.search(rb"[0-9a-f]{64}", original).group()
        edits = {
            "crlf": original.replace(b"\n", b"\r\n"),
            "lone cr": original.replace(b"RestartSec=5\n", b"RestartSec=5\r"),
            "no final newline": original.rstrip(b"\n"),
            "invalid utf-8": original.replace(b"RestartSec=5", b"RestartSec=5\xff"),
            "digest in capitals": original.replace(digest, digest.upper(), 1),
        }
        for name, edited in edits.items():
            with self.subTest(name):
                path.write_bytes(edited)
                with self.assertRaises(omaplay.Failure):
                    omaplay.write_unit()
                self.assertEqual(path.read_bytes(), edited)

    def test_unchanged_unit_from_before_the_digest_is_replaced(self):
        # Omaplay 1.1.1 to 1.3.0 marked its unit without a digest.
        self.install_fake_soloist()
        path = Path(omaplay.unit_path())
        path.parent.mkdir(parents=True)
        body = omaplay.unit_text().split("\n", 1)[1]
        path.write_text(OLD_UNIT_MARK + "\n" + body)
        omaplay.write_unit()
        self.assertEqual(path.read_text(), omaplay.unit_text())
        path.write_text(OLD_UNIT_MARK + "\n" + body.replace("RestartSec=5", "RestartSec=30"))
        with self.assertRaises(omaplay.Failure):
            omaplay.write_unit()

    real_run_command = staticmethod(omaplay.run_command)
    real_systemctl = staticmethod(omaplay.systemctl)


OLD_UNIT_MARK = "# Written by Omaplay: /soloist setup replaces this file. Delete this line to keep your changes."


# The shape of the real /me/player/devices answer on 2026-12-21, IDs shortened.
DEVICES = {"devices": [
    {"id": "aaa1", "name": "4cf83fc760c1562a5425c697342bd7dab413452c", "type": "AVR", "is_active": False, "volume_percent": 20},
    {"id": "bbb2", "name": "Living Room", "type": "AVR", "is_active": False, "volume_percent": 25},
    {"id": "ccc3", "name": "lennarchy Soloist", "type": "Speaker", "is_active": True, "volume_percent": 40},
    {"id": "ddd4", "name": "Car", "type": "Automobile", "is_restricted": True},
    {"id": "bad id!", "name": "Odd", "type": "Speaker"},
]}


class Cast(TempState):
    def setUp(self):
        super().setUp()
        self.write_token(access_token="tok", expires_at=int(time.time()) + 600)

    def test_devices_lists_castable_ones_and_names_unnamed_receivers(self):
        self.fake(lambda *a: (200, DEVICES))
        self.assertEqual(omaplay.list_devices()["devices"], [
            {"id": "aaa1", "name": "", "code": "4cf8", "type": "AVR", "active": False},
            {"id": "bbb2", "name": "Living Room", "code": "", "type": "AVR", "active": False},
            {"id": "ccc3", "name": "lennarchy Soloist", "code": "", "type": "Speaker", "active": True},
        ])

    def test_installed_soloist_comes_first_even_when_spotify_leaves_it_out(self):
        self.install_fake_soloist()
        self.fake_commands(lambda argv: (0, "soloist: running\n  logged in: yes\n  active device: yes\n", ""))
        listed = [d for d in DEVICES["devices"] if d["name"] != "lennarchy Soloist"]
        self.fake(lambda *a: (200, {"devices": listed}))
        devices = omaplay.list_devices()["devices"]
        self.assertEqual(devices[0], {"id": "soloist", "name": omaplay.soloist_name(), "code": "", "type": "Speaker", "active": True})
        self.assertEqual([d["id"] for d in devices[1:]], ["aaa1", "bbb2"])

    def test_spotifys_own_soloist_entry_is_not_listed_twice(self):
        self.install_fake_soloist()
        self.fake_commands(lambda argv: (2, "soloist: not running", ""))
        renamed = [dict(d, name=omaplay.soloist_name()) if d["id"] == "ccc3" else d for d in DEVICES["devices"]]
        self.fake(lambda *a: (200, {"devices": renamed}))
        devices = omaplay.list_devices()["devices"]
        self.assertEqual([d["id"] for d in devices], ["soloist", "aaa1", "bbb2"])
        self.assertFalse(devices[0]["active"])

    def test_cast_to_soloist_goes_through_soloist(self):
        self.install_fake_soloist()
        self.fake(lambda *a: self.fail("no Web API request expected"))
        self.assertEqual(omaplay.cast("soloist"), {"ok": True})
        self.assertEqual(self.ctl_calls(), [["activate"], ["play"]])

    def test_cast_moves_playback_and_plays(self):
        self.fake(lambda m, url, f, b: (200, DEVICES) if url.endswith("/devices") else (204, None))
        omaplay.cast("bbb2")
        self.assertEqual(self.calls[0], ("PUT", omaplay.API + "/me/player", None, {"device_ids": ["bbb2"], "play": True}))

    def sticky_remote(self, unavailable=()):
        """Spotify with nothing playing: plays on any device but those listed."""
        def handler(method, url, form, body):
            if url.endswith("/devices"):
                return 200, DEVICES
            if "/search?" in url:
                return 200, AIC_RESULTS
            if method == "PUT" and any(f"device_id={d}" in url for d in unavailable):
                return 404, {"error": {"status": 404, "message": "Device not found"}}
            return 204, None
        return handler

    def play_puts(self):
        return [url.split("?")[1] for method, url, _, _ in self.calls if method == "PUT" and "/me/player/play?" in url]

    def test_a_cast_device_stays_chosen_for_the_next_song(self):
        self.install_fake_soloist()
        self.fake_commands(lambda argv: (0, "", ""))
        self.fake(self.sticky_remote())
        omaplay.cast("bbb2")
        result = omaplay.play("alice in chains unplugged")
        self.assertEqual((result["player"], result["device"]), ("cast", "Living Room"))
        self.assertEqual(self.play_puts(), ["device_id=bbb2"])
        self.assertNotIn(["play", "spotify:album:unplugged"], self.ctl_calls())

    def test_an_unavailable_cast_device_plays_here_and_stays_chosen(self):
        self.install_fake_soloist()
        self.fake_commands(lambda argv: (0, "", ""))
        self.fake(self.sticky_remote())
        omaplay.cast("bbb2")
        self.fake(self.sticky_remote(unavailable=("bbb2",)))
        result = omaplay.play("alice in chains unplugged")
        self.assertEqual((result["player"], result["unavailable"]), ("soloist", "Living Room"))
        self.fake(self.sticky_remote())
        self.assertEqual(omaplay.play("alice in chains unplugged")["player"], "cast")

    def test_casting_to_soloist_forgets_the_chosen_device(self):
        self.install_fake_soloist()
        self.fake_commands(lambda argv: (0, "", ""))
        self.fake(self.sticky_remote())
        omaplay.cast("bbb2")
        omaplay.cast("soloist")
        self.calls.clear()
        self.assertEqual(omaplay.play("alice in chains unplugged")["player"], "soloist")
        self.assertEqual(self.play_puts(), [])

    def test_cast_refuses_a_malformed_id_without_a_request(self):
        self.fake(lambda *a: self.fail("no request expected"))
        with self.assertRaises(omaplay.Failure):
            omaplay.cast("bbb2&device_ids=x")

    def test_unknown_device_is_a_device_error(self):
        self.fake(lambda *a: (404, {"error": {"status": 404, "message": "Device not found"}}))
        with self.assertRaises(omaplay.Failure) as caught:
            omaplay.cast("gone1")
        self.assertEqual(caught.exception.code, "api")


LIBRARY_SCOPE = "user-read-playback-state user-modify-playback-state playlist-read-private user-library-read user-follow-read"


def page(items, next_url=None, total=None):
    return {"items": items, "next": next_url, "total": len(items) if total is None else total}


def lib_track(name, uri, artist="Alice In Chains"):
    return {"name": name, "uri": uri, "id": uri.rsplit(":", 1)[-1], "artists": [{"name": artist}]}


class Library(TempState):
    def setUp(self):
        super().setUp()
        self.write_token(access_token="tok", expires_at=int(time.time()) + 600, scope=LIBRARY_SCOPE)
        self.api = {
            "/me": (200, {"id": "cody.b"}),
            "/me/playlists": (200, page([
                {"name": "Road Trip", "id": "pl1", "uri": "spotify:playlist:pl1", "owner": {"display_name": "cody"}, "snapshot_id": "v1"},
                {"name": "Broken", "id": "", "uri": "spotify:playlist:"},
            ], omaplay.API + "/me/playlists?limit=50&offset=50", total=51)),
            "/me/playlists@50": (200, page([{"name": "Gym", "id": "pl2", "uri": "spotify:playlist:pl2", "owner": {"display_name": "cody"}}], total=51)),
            "/me/albums": (200, page([{"album": {"name": "Unplugged", "id": "al1", "uri": "spotify:album:al1", "artists": [{"name": "Alice In Chains"}]}}])),
            "/me/following": (200, {"artists": page([{"name": "Alice In Chains", "id": "ar1", "uri": "spotify:artist:ar1"}],
                                                   "https://example.invalid/steal")}),
            "/playlists/pl1/items": (200, page([
                {"item": lib_track("Nutshell", "spotify:track:t1")},
                {"track": lib_track("Brother", "spotify:track:t2")},
                {"item": {"name": "my demo", "uri": "spotify:local:x:y:z:1"}},
                {"item": None},
            ])),
            "/albums/al1/tracks": (200, page([lib_track("Nutshell", "spotify:track:t1")])),
            "/artists/ar1/albums": (200, page([{"name": "Dirt", "id": "al2", "uri": "spotify:album:al2", "artists": [{"name": "Alice In Chains"}]}])),
            "/me/tracks": (200, page([{"track": lib_track("Would?", "spotify:track:t3")}])),
        }
        self.fake(self.answer)

    def answer(self, method, url, form, body):
        if method != "GET":
            return 204, None
        path, _, query = url.replace(omaplay.API, "").partition("?")
        offset = omaplay.urllib.parse.parse_qs(query).get("offset", ["0"])[0]
        key = path if offset == "0" else f"{path}@{offset}"
        if key in self.api:
            return self.api[key]
        if f"{path}?{query}" in self.api:
            return self.api[f"{path}?{query}"]
        if path in self.api:
            # Spotify answers a page past the end with no items.
            return 200, page([], total=0)
        return 404, {"error": {"status": 404, "message": "nope"}}

    def test_library_lists_liked_songs_then_playlists_albums_and_artists(self):
        items = omaplay.library()["items"]
        self.assertEqual([(i["kind"], i["name"]) for i in items], [
            ("liked", ""), ("playlist", "Road Trip"), ("playlist", "Gym"),
            ("album", "Unplugged"), ("artist", "Alice In Chains")])
        self.assertEqual(items[0], {"kind": "liked", "id": "cody.b", "name": "", "by": "", "uri": "spotify:user:cody.b:collection"})
        self.assertEqual(items[3]["by"], "Alice In Chains")

    def test_pages_after_the_first_load_at_the_same_time(self):
        # Pages 2 and 3 answer only once both are asked for, so loading them
        # one after the other fails.
        both = threading.Barrier(2, timeout=2)
        def album_page(n):
            def answer():
                both.wait()
                return 200, page([{"album": {"name": f"Album {n}", "id": f"al{n}", "uri": f"spotify:album:al{n}"}}], total=101)
            return answer
        self.api["/me/albums"] = (200, page([{"album": {"name": "Album 0", "id": "al0", "uri": "spotify:album:al0"}}], total=101))
        self.api["/me/albums@50"] = album_page(1)
        self.api["/me/albums@100"] = album_page(2)
        answer = self.answer

        def held(*args):
            result = answer(*args)
            return result() if callable(result) else result
        self.fake(held)
        names = [i["name"] for i in omaplay.library()["items"] if i["kind"] == "album"]
        self.assertEqual(names, ["Album 0", "Album 1", "Album 2"])

    def test_the_library_is_saved_and_read_back_without_a_request(self):
        self.assertEqual(omaplay.library(cached=True), {"ok": True, "items": None})
        loaded = omaplay.library()["items"]
        self.calls.clear()
        self.assertEqual(omaplay.library(cached=True), {"ok": True, "items": loaded})
        self.assertEqual(self.calls, [])
        saved = Path(omaplay.cache_dir()) / "library.json"
        self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
        self.assertEqual(saved.parent.stat().st_mode & 0o777, 0o700)

    def test_an_album_opened_once_opens_again_without_a_request(self):
        self.assertIsNone(omaplay.open_item("album", "al1", cached=True)["items"])
        opened = omaplay.open_item("album", "al1")
        self.assertEqual(Path(omaplay.cache_dir()).stat().st_mode & 0o777, 0o700)
        self.calls.clear()
        again = omaplay.open_item("album", "al1", cached=True)
        self.assertEqual((again["items"], again["fresh"]), (opened["items"], True))
        self.assertEqual(self.calls, [])

    def test_a_saved_playlist_is_fresh_only_while_its_snapshot_matches(self):
        omaplay.library()
        omaplay.open_item("playlist", "pl1")
        self.assertTrue(omaplay.open_item("playlist", "pl1", cached=True)["fresh"])
        self.api["/me/playlists"][1]["items"][0]["snapshot_id"] = "v2"
        omaplay.library()
        stale = omaplay.open_item("playlist", "pl1", cached=True)
        self.assertEqual((len(stale["items"]), stale["fresh"]), (2, False))

    def test_liked_songs_and_artists_are_never_fresh(self):
        omaplay.open_item("liked", "cody.b")
        omaplay.open_item("artist", "ar1")
        self.assertFalse(omaplay.open_item("liked", "cody.b", cached=True)["fresh"])
        self.assertFalse(omaplay.open_item("artist", "ar1", cached=True)["fresh"])

    def test_only_the_newest_opened_items_are_kept(self):
        for n in range(omaplay.MAX_CACHED + 5):
            self.api[f"/albums/x{n}/tracks"] = (200, page([lib_track("Song", "spotify:track:t1")]))
            omaplay.open_item("album", f"x{n}")
            os.utime(omaplay.opened_path("album", f"x{n}"), (n, n))
        kept = os.listdir(os.path.dirname(omaplay.opened_path("album", "x0")))
        self.assertEqual(len(kept), omaplay.MAX_CACHED)
        self.assertNotIn("album-x0.json", kept)

    def test_logout_forgets_the_saved_library(self):
        omaplay.library()
        omaplay.logout()
        self.assertFalse(os.path.exists(omaplay.cache_dir()))

    def test_next_pages_are_followed_only_on_spotifys_api(self):
        omaplay.library()
        self.assertNotIn("example.invalid", " ".join(url for _, url, _, _ in self.calls))

    def test_a_sign_in_without_library_access_asks_to_sign_in_again(self):
        self.write_token(access_token="tok", expires_at=int(time.time()) + 600)
        self.calls.clear()
        with self.assertRaises(omaplay.Failure) as caught:
            omaplay.library()
        self.assertEqual(caught.exception.code, "rescope")
        self.assertEqual(self.calls, [])

    def test_spotify_refusing_for_scope_asks_to_sign_in_again(self):
        self.api["/me/albums"] = (403, {"error": {"status": 403, "message": "Insufficient client scope"}})
        with self.assertRaises(omaplay.Failure) as caught:
            omaplay.library()
        self.assertEqual(caught.exception.code, "rescope")

    def test_opening_a_playlist_lists_its_playable_songs(self):
        opened = omaplay.open_item("playlist", "pl1")
        self.assertEqual(opened["context"], "spotify:playlist:pl1")
        self.assertEqual([(i["kind"], i["name"], i["uri"]) for i in opened["items"]],
                         [("track", "Nutshell", "spotify:track:t1"), ("track", "Brother", "spotify:track:t2")])

    def test_opening_albums_artists_and_liked_songs(self):
        self.assertEqual(omaplay.open_item("album", "al1")["context"], "spotify:album:al1")
        artist = omaplay.open_item("artist", "ar1")
        self.assertEqual((artist["context"], artist["items"][0]["kind"], artist["items"][0]["name"]), ("spotify:artist:ar1", "album", "Dirt"))
        liked = omaplay.open_item("liked", "cody.b")
        self.assertEqual((liked["context"], liked["items"][0]["name"]), ("spotify:user:cody.b:collection", "Would?"))

    def test_a_playlist_spotify_wont_open_says_so(self):
        with self.assertRaises(omaplay.Failure) as caught:
            omaplay.open_item("playlist", "editorial1")
        self.assertEqual(caught.exception.code, "closed")

    def test_open_and_start_refuse_malformed_input_without_a_request(self):
        self.calls.clear()
        for args in (("song", "pl1"), ("playlist", "pl1&x=y"), ("liked", "a/b")):
            with self.subTest(args=args), self.assertRaises(omaplay.Failure):
                omaplay.open_item(*args)
        for args in (("spotify:playlist:pl1?x",), ("spotify:album:al1", "spotify:album:al2"), ("https://evil.invalid/",)):
            with self.subTest(args=args), self.assertRaises(omaplay.Failure):
                omaplay.start(*args)
        self.assertEqual(self.calls, [])

    def test_start_plays_a_context_from_the_chosen_song(self):
        omaplay.write_private_json(omaplay.cast_path(), {"id": "bbb2", "name": "Living Room"})
        result = omaplay.start("spotify:playlist:pl1", "spotify:track:t2")
        self.assertEqual((result["player"], result["device"]), ("cast", "Living Room"))
        self.assertEqual(self.calls[-1][3], {"context_uri": "spotify:playlist:pl1", "offset": {"uri": "spotify:track:t2"}})

    def test_start_from_a_song_on_soloist_goes_through_its_connect_device(self):
        self.install_fake_soloist()
        self.api["/me/player/devices"] = (200, {"devices": [{"id": "solo9", "name": omaplay.soloist_name(), "type": "Speaker"}]})
        result = omaplay.start("spotify:album:al1", "spotify:track:t1")
        self.assertEqual(result["player"], "soloist")
        self.assertEqual(self.calls[-1][:2], ("PUT", omaplay.API + "/me/player/play?device_id=solo9"))
        self.assertNotIn(["play", "spotify:album:al1"], self.ctl_calls())

    def test_start_without_a_song_plays_the_whole_context_on_soloist(self):
        self.install_fake_soloist()
        self.assertEqual(omaplay.start("spotify:album:al1")["player"], "soloist")
        self.assertEqual(self.ctl_calls()[-1], ["play", "spotify:album:al1"])

    def test_the_token_keeps_its_scope_through_a_refresh(self):
        self.write_token(access_token="old", expires_at=0, scope=LIBRARY_SCOPE)
        self.fake(lambda m, url, f, b: (200, {"access_token": "new", "expires_in": 3600}))
        omaplay.access_token()
        self.assertEqual(omaplay.read_json(omaplay.token_path())["scope"], LIBRARY_SCOPE)


class RemotePlayer(TempState):
    def setUp(self):
        super().setUp()
        self.write_token(access_token="tok", expires_at=int(time.time()) + 600)
        self.state = {"is_playing": True, "shuffle_state": False, "device": {"id": "bbb2", "volume_percent": 25}}

    def remote(self, method, url, form, body):
        if method == "GET" and url.endswith("/me/player"):
            return (200, self.state) if self.state else (204, None)
        return 204, None

    def last_put(self):
        return self.calls[-1][0], self.calls[-1][1].replace(omaplay.API + "/me/player/", "")

    def test_relative_volume_starts_from_the_device_volume(self):
        self.fake(self.remote)
        omaplay.player(["volume", "+10"])
        self.assertEqual(self.last_put(), ("PUT", "volume?volume_percent=35"))
        omaplay.player(["volume", "-40"])
        self.assertEqual(self.last_put(), ("PUT", "volume?volume_percent=0"))

    def test_mute_remembers_the_volume_and_mute_again_restores_it(self):
        self.fake(self.remote)
        omaplay.player(["mute"])
        self.assertEqual(self.last_put(), ("PUT", "volume?volume_percent=0"))
        self.state["device"]["volume_percent"] = 0
        omaplay.player(["mute"])
        self.assertEqual(self.last_put(), ("PUT", "volume?volume_percent=25"))

    def test_toggle_and_shuffle_read_the_current_state(self):
        self.fake(self.remote)
        omaplay.player(["toggle"])
        self.assertEqual(self.last_put(), ("PUT", "pause"))
        omaplay.player(["shuffle", "toggle"])
        self.assertEqual(self.last_put(), ("PUT", "shuffle?state=true"))

    def test_play_with_nothing_playing_starts_soloist(self):
        self.state = None
        self.install_fake_soloist()
        self.fake(self.remote)
        self.assertEqual(omaplay.player(["play"]), {"ok": True})
        self.assertEqual(self.ctl_calls()[-1], ["play"])

    def test_play_with_nothing_playing_resumes_on_the_chosen_cast_device(self):
        self.state = None
        self.install_fake_soloist()
        self.fake(lambda m, url, f, b: (200, DEVICES) if url.endswith("/devices") else self.remote(m, url, f, b))
        omaplay.cast("bbb2")
        self.calls.clear()
        self.assertEqual(omaplay.player(["play"]), {"ok": True})
        self.assertEqual(self.calls[-1], ("PUT", omaplay.API + "/me/player", None, {"device_ids": ["bbb2"], "play": True}))
        self.assertNotIn(["play"], self.ctl_calls())

    def test_next_with_nothing_playing_reports_no_device(self):
        self.state = None
        self.fake(lambda m, url, f, b: (404, {"error": {"status": 404, "message": "x", "reason": "NO_ACTIVE_DEVICE"}}))
        with self.assertRaises(omaplay.Failure) as caught:
            omaplay.player(["next"])
        self.assertEqual(caught.exception.code, "device")

    def test_bad_player_commands_are_refused_before_any_request(self):
        self.fake(lambda *a: self.fail("no request expected"))
        for args in (["dance"], ["next", "now"], ["volume", "loud"], ["volume"], ["shuffle", "maybe"], []):
            with self.subTest(args=args), self.assertRaises(omaplay.Failure) as caught:
                omaplay.player(args)
            self.assertEqual(caught.exception.code, "usage")

    def test_now_names_the_track_and_device(self):
        self.state = dict(self.state, item=track("Time", "Pink Floyd", "spotify:track:t"), device={"name": "Living Room"})
        self.fake(self.remote)
        self.assertEqual(omaplay.now(), {"ok": True, "title": "Time", "by": "Pink Floyd", "device": "Living Room", "playing": True})


class Queue(TempState):
    def setUp(self):
        super().setUp()
        self.write_token(access_token="tok", expires_at=int(time.time()) + 600)

    def test_queue_adds_the_best_song(self):
        results = {"tracks": {"items": [track("Black Hole Sun", "Soundgarden", "spotify:track:bhs")]}}
        self.fake(lambda m, url, f, b: (200, results) if m == "GET" else (204, None))
        self.assertEqual(omaplay.queue("black hole sun"), {"ok": True, "title": "Black Hole Sun", "by": "Soundgarden"})
        self.assertEqual(self.calls[-1][:2], ("POST", omaplay.API + "/me/player/queue?uri=spotify%3Atrack%3Abhs"))

    def test_queue_with_nothing_playing_is_a_device_error(self):
        results = {"tracks": {"items": [track("Rooster", "Alice In Chains", "spotify:track:r")]}}
        self.fake(lambda m, url, f, b: (200, results) if m == "GET" else (404, {"error": {"status": 404, "message": "x", "reason": "NO_ACTIVE_DEVICE"}}))
        with self.assertRaises(omaplay.Failure) as caught:
            omaplay.queue("rooster")
        self.assertEqual(caught.exception.code, "device")


class Like(TempState):
    def setUp(self):
        super().setUp()
        self.write_token(access_token="tok", expires_at=int(time.time()) + 600, scope=omaplay.SCOPES)

    def test_like_saves_the_song_playing_to_the_library(self):
        playing = {"is_playing": True, "item": track("Rooster", "Alice In Chains", "spotify:track:r00")}
        self.fake(lambda m, url, f, b: (200, playing) if m == "GET" else (200, None))
        self.assertEqual(omaplay.like(), {"ok": True, "title": "Rooster", "by": "Alice In Chains"})
        self.assertEqual(self.calls[-1][:2], ("PUT", omaplay.API + "/me/library?uris=spotify%3Atrack%3Ar00"))

    def test_like_with_nothing_playing_is_a_device_error(self):
        self.fake(lambda m, url, f, b: (204, None))
        with self.assertRaises(omaplay.Failure) as caught:
            omaplay.like()
        self.assertEqual(caught.exception.code, "device")
        self.assertEqual([c[0] for c in self.calls], ["GET"])

    def test_like_needs_a_sign_in_that_may_change_the_library(self):
        self.write_token(access_token="tok", expires_at=int(time.time()) + 600, scope=LIBRARY_SCOPE)
        self.fake(lambda *a: self.fail("no request expected"))
        with self.assertRaises(omaplay.Failure) as caught:
            omaplay.like()
        self.assertEqual(caught.exception.code, "rescope")

    def test_sign_in_asks_for_the_scope_like_needs(self):
        self.assertIn("user-library-modify", omaplay.SCOPES.split())


class Hardening(TempState):
    def test_private_writes_leave_no_temp_files_even_when_they_fail(self):
        path = omaplay.token_path()
        omaplay.write_private_json(path, {"a": 1})
        with self.assertRaises(TypeError):
            omaplay.write_private_json(path, {"a": object()})
        self.assertEqual(os.listdir(os.path.dirname(path)), ["token.json"])
        self.assertEqual(json.loads(Path(path).read_text()), {"a": 1})
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)

    def test_two_runs_at_once_refresh_the_sign_in_once(self):
        self.write_token()
        refreshes = []
        started = threading.Event()

        def handler(method, url, form, body):
            refreshes.append(form["refresh_token"])
            started.set()
            time.sleep(0.2)
            return 200, {"access_token": f"new{len(refreshes)}", "expires_in": 3600, "refresh_token": "r2"}
        self.fake(handler)
        results = []
        first = threading.Thread(target=lambda: results.append(omaplay.access_token()))
        first.start()
        started.wait(2)
        results.append(omaplay.access_token())
        first.join()
        self.assertEqual(refreshes, ["r1"])
        self.assertEqual(sorted(results), ["new1", "new1"])

    def test_an_oversized_answer_counts_as_none(self):
        self.assertIsNone(omaplay.parse_body(b"{}" + b" " * omaplay.MAX_RESPONSE))
        self.assertEqual(omaplay.parse_body(b'{"a": 1}'), {"a": 1})

    def test_signed_in_requests_follow_no_redirect(self):
        # A redirect would carry the Authorization header to wherever it points.
        request = omaplay.urllib.request.Request("https://api.spotify.com/v1/x", headers={"Authorization": "Bearer t"})
        for target in ("https://example.invalid/", "https://api.spotify.com/v1/y"):
            with self.subTest(target=target), self.assertRaises(omaplay.urllib.error.URLError):
                omaplay.NoRedirects().redirect_request(request, None, 302, "Found", {}, target)

    def test_the_unit_is_replaced_whole_and_never_through_a_link(self):
        self.install_fake_soloist()
        unit = Path(omaplay.unit_path())
        omaplay.write_unit()
        omaplay.write_unit()
        self.assertIn("ExecStart=", unit.read_text())
        self.assertEqual(unit.stat().st_mode & 0o777, 0o644)
        self.assertEqual(os.listdir(unit.parent), [unit.name])
        other = Path(self.dir.name) / "unrelated.txt"
        other.write_text("keep me")
        unit.unlink()
        unit.symlink_to(other)
        with self.assertRaises(omaplay.Failure) as caught:
            omaplay.write_unit()
        self.assertEqual(caught.exception.code, "soloist_unit")
        self.assertEqual(other.read_text(), "keep me")

    def test_the_unit_quotes_a_path_systemd_would_misread(self):
        self.assertEqual(omaplay.unit_quote('/home/a "b"/100%$x\\y'), '"/home/a \\"b\\"/100%%$$x\\\\y"')
        with self.assertRaises(omaplay.Failure):
            omaplay.unit_quote("/home/a\nExecStartPre=/bin/evil")

    def test_a_soloist_that_never_signs_in_after_a_start_gives_up_quickly(self):
        self.install_fake_soloist()
        clock = self.fake_clock()
        start = clock[0]
        # First answer 2 (not running), then 3 (running, not signed in) for ever.
        answers = iter([2])
        self.fake_commands(lambda argv: ((next(answers, 3), "", "") if argv[1:2] == ["ctl"] else (1 if "is-failed" in argv else 0, "", "")))
        self.assertFalse(omaplay.ensure_soloist())
        self.assertLessEqual(clock[0] - start, omaplay.SOLOIST_LOGIN_WAIT + 1)

    def test_a_soloist_that_exits_for_good_gives_up_at_once(self):
        self.install_fake_soloist()
        clock = self.fake_clock()
        start = clock[0]
        self.fake_commands(lambda argv: (2, "", "") if argv[1:2] == ["ctl"] else (0, "", ""))
        self.assertFalse(omaplay.ensure_soloist())
        self.assertLess(clock[0] - start, 2)

    def test_a_token_file_of_the_wrong_shape_means_signed_out(self):
        omaplay.write_private_json(omaplay.config_path(), {"client_id": CLIENT_ID})
        Path(omaplay.token_path()).parent.mkdir(parents=True)
        Path(omaplay.token_path()).write_text("[1, 2]")
        with self.assertRaises(omaplay.Failure) as caught:
            omaplay.access_token()
        self.assertEqual(caught.exception.code, "login")

    def test_an_unexpected_error_still_answers_in_json(self):
        Path(omaplay.config_path()).parent.mkdir(parents=True)
        Path(omaplay.config_path()).write_text("[1, 2]")
        result = subprocess.run([sys.executable, str(SCRIPT), "login"], capture_output=True, text=True, env=dict(os.environ), check=False)
        answer = json.loads(result.stdout)
        self.assertEqual((answer["ok"], answer["error"]), (False, "internal"))


class Cli(unittest.TestCase):
    def run_cli(self, *args):
        with tempfile.TemporaryDirectory() as home:
            env = {"PATH": os.environ["PATH"], "HOME": home}
            proc = subprocess.run([sys.executable, "-I", str(SCRIPT), *args], check=False, capture_output=True, text=True, env=env, timeout=20)
        return proc.returncode, json.loads(proc.stdout)

    def test_status_without_sign_in(self):
        self.assertEqual(self.run_cli("status"), (0, {"ok": True, "clientId": False, "signedIn": False, "daysLeft": 0}))

    def test_play_before_setup_reports_the_missing_app(self):
        code, out = self.run_cli("play", "anything")
        self.assertEqual((code, out["ok"], out["error"]), (1, False, "client_id"))

    def test_unknown_command_is_a_usage_error(self):
        code, out = self.run_cli("dance")
        self.assertEqual((code, out["error"]), (1, "usage"))


if __name__ == "__main__":
    unittest.main()
