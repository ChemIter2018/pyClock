import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pet"))
from storage import SaveStore, canonical_json, crc32_bytes, load_wifi_config, save_wifi_config  # noqa: E402


class TestStorage(unittest.TestCase):
    def test_canonical_json_is_key_order_independent(self):
        a = canonical_json({"b": 1, "a": [True, None, "你好"]})
        b = canonical_json({"a": [True, None, "你好"], "b": 1})
        self.assertEqual(a, b)
        self.assertEqual(crc32_bytes(a.encode("utf-8")), crc32_bytes(b.encode("utf-8")))

    def test_atomic_save_and_primary_load(self):
        with tempfile.TemporaryDirectory() as td:
            store = SaveStore(td)
            self.assertTrue(store.save({"name": "小团子", "hunger": 85}))
            data, src = store.load()
            self.assertEqual(src, "primary")
            self.assertEqual(data["name"], "小团子")
            self.assertEqual(data["hunger"], 85)

            # Second save rotates previous primary into .bak
            self.assertTrue(store.save({"name": "小团子", "hunger": 60}))
            self.assertTrue(os.path.exists(os.path.join(td, "pet_save.bak")))
            data2, src2 = store.load()
            self.assertEqual(src2, "primary")
            self.assertEqual(data2["hunger"], 60)

    def test_corrupt_primary_falls_back_to_backup(self):
        with tempfile.TemporaryDirectory() as td:
            store = SaveStore(td)
            store.save({"name": "小团子", "hunger": 88})
            store.save({"name": "小团子", "hunger": 72})
            # Simulate power cut corrupting primary file
            with open(os.path.join(td, "pet_save.json"), "wb") as f:
                f.write(b'{"schema_version":1,"data":{"name":"corrupt')
            data, src = store.load()
            self.assertEqual(src, "backup")
            self.assertEqual(data["hunger"], 88)

    def test_tampered_crc_falls_back_to_backup(self):
        with tempfile.TemporaryDirectory() as td:
            store = SaveStore(td)
            store.save({"name": "v1", "hunger": 50})
            store.save({"name": "v2", "hunger": 99})
            p_path = os.path.join(td, "pet_save.json")
            with open(p_path, "r", encoding="utf-8") as f:
                raw = json.loads(f.read())
            raw["data"]["hunger"] = 1
            with open(p_path, "w", encoding="utf-8") as f:
                f.write(json.dumps(raw))
            data, src = store.load()
            self.assertEqual(src, "backup")
            self.assertEqual(data["name"], "v1")

    def test_empty_directory_returns_none(self):
        with tempfile.TemporaryDirectory() as td:
            data, src = SaveStore(td).load()
            self.assertIsNone(data)
            self.assertEqual(src, "none")

    def test_wifi_config_reads_json_and_falls_back_to_legacy_wifi_txt(self):
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "wifi.txt"), "w", encoding="utf-8") as f:
                f.write('{"SSID":"MU","PASSWORD":"secret","CITY":"北京"}')
            cfg = load_wifi_config(td)
            self.assertEqual(cfg, {"SSID": "MU", "PASSWORD": "secret"})

            self.assertTrue(save_wifi_config("HomeNet", "pass123", td))
            cfg2 = load_wifi_config(td)
            self.assertEqual(cfg2, {"SSID": "HomeNet", "PASSWORD": "pass123"})

    def test_save_non_serializable_returns_false(self):
        with tempfile.TemporaryDirectory() as td:
            store = SaveStore(td)
            self.assertFalse(store.save({"bad": object()}))
            self.assertFalse(os.path.exists(store.tmp))

    def test_wifi_config_rejects_none_ssid_and_non_dict_json(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertFalse(save_wifi_config(None, "x", td))
            self.assertFalse(save_wifi_config(123, "x", td))
            self.assertFalse(os.path.exists(os.path.join(td, "wifi.json")))

            with open(os.path.join(td, "wifi.json"), "w", encoding="utf-8") as f:
                f.write('{"SSID": null, "PASSWORD": "x"}')
            self.assertIsNone(load_wifi_config(td))

            with open(os.path.join(td, "wifi.json"), "w", encoding="utf-8") as f:
                f.write('["not", "a", "dict"]')
            self.assertIsNone(load_wifi_config(td))


if __name__ == "__main__":
    unittest.main()
