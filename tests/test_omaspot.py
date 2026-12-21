"""Tests for bin/omaspot. The network is faked at omaspot.request; files go to a
throwaway XDG directory. Run: python3 -m unittest discover -s tests"""

import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "bin" / "omaspot"
loader = importlib.machinery.SourceFileLoader("omaspot", str(SCRIPT))
spec = importlib.util.spec_from_loader("omaspot", loader)
omaspot = importlib.util.module_from_spec(spec)
loader.exec_module(omaspot)

CLIENT_ID = "0123456789abcdef0123456789abcdef"


def artist(name, uri="spotify:artist:a"):
    return {"name": name, "uri": uri}


def album(name, by, uri):
    return {"name": name, "uri": uri, "artists": [artist(by)]}


def track(name, by, uri):
    return {"name": name, "uri": uri, "artists": [artist(by)]}


# The shape /v1/search returns, cut down to the fields omaspot reads.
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
                    "XDG_STATE_HOME": os.path.join(self.dir.name, "state")}
        saved = {k: os.environ.get(k) for k in self.env}
        os.environ.update(self.env)
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v) for k, v in saved.items()])
        real_request = omaspot.request
        self.addCleanup(lambda: setattr(omaspot, "request", real_request))
        self.calls = []

    def fake(self, handler):
        def request(method, url, form=None, body=None, token=None):
            self.calls.append((method, url, form, body))
            return handler(method, url, form, body)
        omaspot.request = request

    def write_token(self, **fields):
        token = {"access_token": "old", "refresh_token": "r1", "expires_at": 0, "authorized_at": 1000}
        token.update(fields)
        omaspot.write_private_json(omaspot.token_path(), token)
        omaspot.write_private_json(omaspot.config_path(), {"client_id": CLIENT_ID})


class Ranking(unittest.TestCase):
    def test_album_wins_for_artist_plus_album_words(self):
        kind, item = omaspot.best_match(AIC_RESULTS, "Alice in Chains unplugged", omaspot.TYPES)
        self.assertEqual((kind, item["uri"]), ("album", "spotify:album:unplugged"))

    def test_artist_wins_when_query_is_the_artist_name(self):
        kind, item = omaspot.best_match(AIC_RESULTS, "alice in chains", omaspot.TYPES)
        self.assertEqual((kind, item["uri"]), ("artist", "spotify:artist:aic"))

    def test_accents_and_case_do_not_matter(self):
        results = {"tracks": {"items": [track("Café del Mar", "Energy 52", "spotify:track:c")]}}
        _, item = omaspot.best_match(results, "CAFE DEL MAR", ("track",))
        self.assertEqual(item["uri"], "spotify:track:c")

    def test_null_items_and_empty_results_give_no_match(self):
        self.assertIsNone(omaspot.best_match({"playlists": {"items": [None]}}, "x", ("playlist",)))
        self.assertIsNone(omaspot.best_match({}, "x", omaspot.TYPES))


class Devices(unittest.TestCase):
    def test_active_device_wins(self):
        devices = [{"id": "a", "name": "lennarchy", "type": "Computer"},
                   {"id": "b", "name": "Phone", "type": "Smartphone", "is_active": True}]
        self.assertEqual(omaspot.pick_device(devices, "lennarchy")["id"], "b")

    def test_this_computer_beats_another_computer(self):
        devices = [{"id": "a", "name": "work-mac", "type": "Computer"},
                   {"id": "b", "name": "Lennarchy", "type": "Computer"}]
        self.assertEqual(omaspot.pick_device(devices, "lennarchy")["id"], "b")

    def test_restricted_and_idless_devices_are_skipped(self):
        devices = [{"id": "a", "type": "Computer", "is_restricted": True, "is_active": True},
                   {"name": "no id", "type": "Computer"}]
        self.assertIsNone(omaspot.pick_device(devices, "lennarchy"))


class Tokens(TempState):
    def test_expired_sign_in_asks_for_login_and_forgets_token(self):
        self.write_token()
        self.fake(lambda *a: (400, {"error": "invalid_grant"}))
        with self.assertRaises(omaspot.Failure) as caught:
            omaspot.access_token()
        self.assertEqual(caught.exception.code, "login")
        self.assertFalse(os.path.exists(omaspot.token_path()))

    def test_refresh_keeps_refresh_token_and_sign_in_date(self):
        self.write_token()
        self.fake(lambda *a: (200, {"access_token": "new", "expires_in": 3600}))
        self.assertEqual(omaspot.access_token(), "new")
        saved = json.loads(Path(omaspot.token_path()).read_text())
        self.assertEqual((saved["refresh_token"], saved["authorized_at"]), ("r1", 1000))
        self.assertEqual(os.stat(omaspot.token_path()).st_mode & 0o777, 0o600)

    def test_fresh_token_is_used_without_a_request(self):
        self.write_token(access_token="still-good", expires_at=int(time.time()) + 600)
        self.fake(lambda *a: self.fail("no request expected"))
        self.assertEqual(omaspot.access_token(), "still-good")

    def test_bad_client_id_is_refused_and_not_saved(self):
        with self.assertRaises(omaspot.Failure) as caught:
            omaspot.login("not-a-client-id")
        self.assertEqual(caught.exception.code, "client_id")
        self.assertFalse(os.path.exists(omaspot.config_path()))


class Play(TempState):
    def test_plays_best_album_as_context_on_this_computer(self):
        self.write_token(access_token="tok", expires_at=int(time.time()) + 600)

        def handler(method, url, form, body):
            if url.startswith(omaspot.API + "/search?"):
                return 200, AIC_RESULTS
            if url == omaspot.API + "/me/player/devices":
                return 200, {"devices": [{"id": "dev1", "name": "elsewhere", "type": "Computer"}]}
            if url.startswith(omaspot.API + "/me/player/play?"):
                return 204, None
            self.fail(f"unexpected {method} {url}")

        self.fake(handler)
        result = omaspot.play("  Alice in Chains   unplugged ")
        self.assertEqual(result, {"ok": True, "type": "album", "title": "Unplugged", "by": "Alice In Chains"})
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
        result = omaspot.play("down in a hole", "track")
        self.assertEqual(result["type"], "track")
        self.assertIn("type=track&", self.calls[0][1])
        self.assertEqual(self.calls[-1][3], {"uris": ["spotify:track:t2"]})

    def test_premium_and_quota_errors_get_their_own_codes(self):
        self.assertEqual(omaspot.api_error(403, {"error": {"status": 403, "message": "x", "reason": "PREMIUM_REQUIRED"}}).code, "premium")
        self.assertEqual(omaspot.api_error(429, {"reason": "QUOTA_EXCEEDED"}).code, "quota")
        self.assertEqual(omaspot.api_error(429, None).code, "rate")
        self.assertEqual(omaspot.api_error(401, None).code, "login")


class Repeat(TempState):
    def test_no_mode_steps_from_current_state(self):
        self.write_token(access_token="tok", expires_at=int(time.time()) + 600)
        self.fake(lambda m, url, f, b: (200, {"repeat_state": "context"}) if m == "GET" else (204, None))
        self.assertEqual(omaspot.repeat(), {"ok": True, "repeat": "track"})
        self.assertTrue(self.calls[-1][1].endswith("/me/player/repeat?state=track"))

    def test_nothing_playing_is_a_device_error(self):
        self.write_token(access_token="tok", expires_at=int(time.time()) + 600)
        self.fake(lambda *a: (204, None))
        with self.assertRaises(omaspot.Failure) as caught:
            omaspot.repeat()
        self.assertEqual(caught.exception.code, "device")

    def test_set_mode_skips_the_state_read(self):
        self.write_token(access_token="tok", expires_at=int(time.time()) + 600)
        self.fake(lambda *a: (204, None))
        omaspot.repeat("off")
        self.assertEqual([c[0] for c in self.calls], ["PUT"])


class Cli(unittest.TestCase):
    def run_cli(self, *args):
        with tempfile.TemporaryDirectory() as home:
            env = {"PATH": os.environ["PATH"], "HOME": home}
            proc = subprocess.run([sys.executable, "-I", str(SCRIPT), *args], check=False, capture_output=True, text=True, env=env, timeout=20)
        return proc.returncode, json.loads(proc.stdout)

    def test_status_without_sign_in(self):
        self.assertEqual(self.run_cli("status"), (0, {"ok": True, "clientId": False, "signedIn": False, "daysLeft": 0}))

    def test_play_without_sign_in_reports_login(self):
        code, out = self.run_cli("play", "anything")
        self.assertEqual((code, out["ok"], out["error"]), (1, False, "login"))

    def test_unknown_command_is_a_usage_error(self):
        code, out = self.run_cli("dance")
        self.assertEqual((code, out["error"]), (1, "usage"))


if __name__ == "__main__":
    unittest.main()
