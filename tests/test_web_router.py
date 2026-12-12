import json
import os
import tempfile
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pet"))
from net_web import AP_TIMEOUT_MS, NetManager, WebRouter, _unquote, parse_http_request  # noqa: E402
from pet_state import PetState  # noqa: E402


class TestWebRouter(unittest.TestCase):
    def setUp(self):
        self.pet = PetState({"stage": 1, "species": "baby_blob", "hunger": 50, "mood": 50})
        self.mutations = []
        self.saved_wifi = []
        self.router = WebRouter(
            self.pet,
            on_mutation=lambda eff, immediate: self.mutations.append((eff, immediate)),
            get_net_info=lambda: ("192.168.3.24", True, True),
            on_save_wifi=lambda s, p: self.saved_wifi.append((s, p)) or True,
        )

    def test_parse_http_request_query_and_body(self):
        raw = b"POST /api/action?type=feed HTTP/1.1\r\nHost: 192.168.3.24\r\nContent-Length: 2\r\n\r\n{}"
        method, path, q, body = parse_http_request(raw)
        self.assertEqual(method, "POST")
        self.assertEqual(path, "/api/action")
        self.assertEqual(q, {"type": "feed"})
        self.assertEqual(body, b"{}")

    def test_get_dashboard_streams_in_small_chunks(self):
        code, ctype, chunks = self.router.handle_lan("GET", "/", {}, b"")
        self.assertEqual(code, 200)
        self.assertIn("text/html", ctype)
        self.assertTrue(all(len(c) <= 1024 for c in chunks))
        html = b"".join(chunks).decode("utf-8")
        self.assertIn("pyPet", html)
        self.assertNotIn("http://cdn", html)
        self.assertNotIn("https://cdn", html)

    def test_get_state_and_post_action_query_and_json(self):
        code, _, chunks = self.router.handle_lan("GET", "/api/state", {}, b"")
        self.assertEqual(code, 200)
        st = json.loads(b"".join(chunks).decode("utf-8"))
        self.assertEqual(st["species"], "baby_blob")
        self.assertEqual(st["ip"], "192.168.3.24")

        code2, _, chunks2 = self.router.handle_lan("POST", "/api/action", {"type": "feed"}, b"")
        self.assertEqual(code2, 200)
        self.assertEqual(self.pet.hunger, 75)
        self.assertTrue(len(self.mutations) == 1)

        code3, _, _ = self.router.handle_lan("POST", "/api/action", {}, b'{"action":"play"}')
        self.assertEqual(code3, 200)
        self.assertEqual(self.pet.mood, 75)

        code_bad, _, _ = self.router.handle_lan("POST", "/api/action", {"type": "invalid"}, b"")
        self.assertEqual(code_bad, 400)

    def test_rename_new_egg_and_debug_boost(self):
        code, _, _ = self.router.handle_lan("POST", "/api/rename", {}, '{"name":"波奇"}'.encode("utf-8"))
        self.assertEqual(code, 200)
        self.assertEqual(self.pet.name, "波奇")

        code_b, _, _ = self.router.handle_lan("POST", "/api/debug_boost", {}, b'{"seconds":200000}')
        self.assertEqual(code_b, 200)
        self.assertEqual(self.pet.stage, 3)

        code_no, _, _ = self.router.handle_lan("POST", "/api/new_egg", {}, b'{"confirm":false}')
        self.assertEqual(code_no, 400)

        code_yes, _, _ = self.router.handle_lan("POST", "/api/new_egg", {}, b'{"confirm":true}')
        self.assertEqual(code_yes, 200)
        self.assertEqual(self.pet.stage, 0)
        self.assertEqual(len(self.pet.pokedex), 1)

    def test_ap_setup_saves_wifi_only(self):
        code, _, chunks, saved = self.router.handle_ap("GET", "/", {}, b"")
        self.assertEqual(code, 200)
        self.assertFalse(saved)
        self.assertIn("pyPet", b"".join(chunks).decode("utf-8"))

        code2, _, _, saved2 = self.router.handle_ap("POST", "/save_wifi", {}, b"ssid=My+WiFi&password=p%40ss")
        self.assertEqual(code2, 200)
        self.assertTrue(saved2)
        self.assertEqual(self.saved_wifi, [("My WiFi", "p@ss")])

    def test_error_responses_and_net_manager_offline(self):
        code404, _, _ = self.router.handle_lan("GET", "/unknown", {}, b"")
        self.assertEqual(code404, 404)

        code_bad_boost, _, _ = self.router.handle_lan("POST", "/api/debug_boost", {}, b'{"seconds":"abc"}')
        self.assertEqual(code_bad_boost, 400)

        code_bad_rename, _, _ = self.router.handle_lan("POST", "/api/rename", {}, b'{"name":"   "}')
        self.assertEqual(code_bad_rename, 400)

        code_missing_ssid, _, _, saved_missing = self.router.handle_ap("POST", "/save_wifi", {}, b"password=123")
        self.assertEqual(code_missing_ssid, 400)
        self.assertFalse(saved_missing)

        with tempfile.TemporaryDirectory() as tmpdir:
            nm = NetManager(self.pet, self.router, base_dir=tmpdir)
            nm.start_background()
            self.assertFalse(nm.wifi_online)
            self.assertEqual(nm.ip, "")
            self.assertFalse(nm.ntp_synced)
            self.assertFalse(nm.ap_active)
            hr, label, epoch = nm.local_time_info()
            self.assertIsNone(hr)
            self.assertEqual(label, "DAY1")
            self.assertEqual(epoch, 0)
            self.assertEqual(nm.poll(1000), {"ntp_just_synced": False, "wifi_changed": False, "ap_exited": False})

    def test_rejected_web_action_does_not_invoke_on_mutation(self):
        self.pet.sleeping = True
        code, _, chunks = self.router.handle_lan("POST", "/api/action", {"type": "play"}, b"")
        self.assertEqual(code, 200)
        body = json.loads(b"".join(chunks).decode("utf-8"))
        self.assertFalse(body["ok"])
        self.assertEqual(self.mutations, [])

    def test_malformed_utf8_and_invalid_percent_encoding_do_not_raise(self):
        raw = b"GET /api/state?bad=%FF&ws=%20%20&space=%+A&half=%20 HTTP/1.1\r\nX-Bad: \xff\xfe\r\n\r\n"
        method, path, query, _ = parse_http_request(raw)
        self.assertEqual(method, "GET")
        self.assertEqual(path, "/api/state")
        self.assertEqual(query["bad"], "?")
        self.assertEqual(_unquote("%FF"), "?")
        self.assertEqual(_unquote("% A"), "% A")

    def test_net_manager_poll_handles_ticks_diff_wraparound(self):
        mask = (1 << 30) - 1
        half = 1 << 29

        def fake_ticks_diff(a, b):
            return ((a - b + half) & mask) - half

        with tempfile.TemporaryDirectory() as tmpdir, mock.patch.object(
            time, "ticks_diff", side_effect=fake_ticks_diff, create=True
        ):
            nm = NetManager(self.pet, self.router, base_dir=tmpdir)
            nm.ap_active = True
            nm._ap_start_ms = (1 << 30) - 1000
            # Wrap past 2^30 without reaching AP_TIMEOUT_MS
            res1 = nm.poll(1000)
            self.assertFalse(res1["ap_exited"])
            # Advance past AP_TIMEOUT_MS across wraparound
            res2 = nm.poll((nm._ap_start_ms + AP_TIMEOUT_MS) & mask)
            self.assertTrue(res2["ap_exited"])


if __name__ == "__main__":
    unittest.main()
