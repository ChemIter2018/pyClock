import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pet"))
from main import PetApp  # noqa: E402
from storage import SaveStore  # noqa: E402


class FakeLCD:
    def __init__(self):
        self.buf_calls = 0

    def fill(self, color):
        pass

    def drawRect(self, x, y, w, h, color, border=1, fillcolor=None):
        pass

    def printStr(self, text, x, y, color, size=1, backcolor=None):
        pass

    def write_buf(self, buf, x, y, w, h):
        self.buf_calls += 1


class FakeBtn:
    def __init__(self):
        self.pressed = False

    def is_pressed(self):
        return self.pressed


class FakeIrqBtn:
    def __init__(self):
        self.pressed = False
        self.queued = []

    def is_pressed(self):
        return self.pressed

    def drain_samples(self, now_ms):
        out = list(self.queued)
        self.queued.clear()
        out.append((self.pressed, now_ms))
        return out


class FakeLed:
    def __init__(self):
        self.state = False

    def set(self, on):
        self.state = bool(on)


class FakeNet:
    def __init__(self):
        self.wifi_online = False
        self.ip = ""
        self.ntp_synced = False
        self.ap_active = False
        self.ap_entered = 0

    def start_background(self, now_ms=0):
        pass

    def enter_ap_setup(self, now_ms):
        self.ap_active = True
        self.ap_entered += 1

    def exit_ap_setup(self, now_ms=0):
        self.ap_active = False

    def local_time_info(self):
        return (14, "14:00", 1797084000) if self.ntp_synced else (None, "DAY1", 0)

    def poll(self, now_ms):
        return {"ntp_just_synced": False, "wifi_changed": False, "ap_exited": False}


class TestMainLoop(unittest.TestCase):
    def test_button_cursor_double_click_and_debounced_save(self):
        with tempfile.TemporaryDirectory() as td:
            store = SaveStore(td)
            lcd, btn, led, net = FakeLCD(), FakeBtn(), FakeLed(), FakeNet()
            app = PetApp(lcd, store, btn, led, net, base_dir=td)

            # Boot render works immediately
            app.step(0)
            self.assertGreater(lcd.buf_calls, 0)
            self.assertEqual(app.cursor_idx, 0)

            # Short click moves cursor to 1 (play)
            btn.pressed = True; app.step(100); app.step(140)
            btn.pressed = False; app.step(200); app.step(240)
            app.step(650)
            self.assertEqual(app.cursor_idx, 1)

            # Double click triggers action (egg shake adds 60s) and schedules debounced save at +3000ms
            btn.pressed = True; app.step(1000); app.step(1040)
            btn.pressed = False; app.step(1100); app.step(1140)
            btn.pressed = True; app.step(1220); app.step(1260)
            btn.pressed = False; app.step(1300); app.step(1340)
            self.assertEqual(app.pet.age_sec, 61)  # 1s tick + 60s shake
            self.assertEqual(store.load()[1], "none")  # debounced, not yet written

            app.step(4500)
            loaded, src = store.load()
            self.assertEqual(src, "primary")
            self.assertEqual(loaded["age_sec"], 64)

    def test_long_press_toggles_detail_and_6s_enters_ap_without_deleting_save(self):
        with tempfile.TemporaryDirectory() as td:
            store = SaveStore(td)
            store.save({"name": "保留我", "stage": 1, "species": "baby_blob", "age_sec": 700})
            app = PetApp(FakeLCD(), store, FakeBtn(), FakeLed(), FakeNet(), base_dir=td)
            self.assertEqual(app.pet.name, "保留我")

            # Long press 1.2s toggles detail view
            app.btn_hal.pressed = True; app.step(0); app.step(40)
            app.btn_hal.pressed = False; app.step(1250); app.step(1300)
            self.assertEqual(app.view, "detail")

            # Very long press 6s enters AP setup without deleting save
            app.btn_hal.pressed = True; app.step(2000); app.step(2040)
            app.step(8050)
            self.assertEqual(app.net.ap_entered, 1)
            self.assertEqual(app.view, "ap_setup")
            self.assertEqual(store.load()[0]["name"], "保留我")

            # Long press 1.2s exits AP setup back to main view
            app.btn_hal.pressed = False; app.step(8100); app.step(8140)
            app.btn_hal.pressed = True; app.step(8200); app.step(8240)
            app.btn_hal.pressed = False; app.step(9450); app.step(9500)
            self.assertEqual(app.view, "main")
            self.assertFalse(app.net.ap_active)

    def test_web_mutation_ntp_hibernation_and_default_net_wiring(self):
        with tempfile.TemporaryDirectory() as td:
            store = SaveStore(td)
            store.save({"stage": 1, "species": "baby_blob", "age_sec": 700, "hunger": 60, "last_epoch": 1797000000})
            net = FakeNet()
            app = PetApp(FakeLCD(), store, FakeBtn(), FakeLed(), net, base_dir=td)
            app.step(0)

            # Web mutation triggers debounced or immediate save and effect icon
            app.on_web_mutation("feed", False, 500)
            self.assertEqual(app._effect_icon, "feed")
            app.step(3500)
            self.assertEqual(store.load()[1], "primary")

            # NTP sync triggers hibernation once and updates day/night state
            net.ntp_synced = True
            net.poll = lambda now_ms: {"ntp_just_synced": True, "wifi_changed": True, "ap_exited": False}
            app.step(3600)
            self.assertEqual(app.pet.energy, 100)
            self.assertEqual(app._effect_icon, "heart")

            # Default NetManager + WebRouter wiring works with net_mgr=None
            app_default = PetApp(FakeLCD(), store, FakeBtn(), FakeLed(), base_dir=td)
            app_default.step(0)
            self.assertFalse(app_default.net.wifi_online)

    def test_irq_buffered_fast_double_click_triggers_action_without_moving_cursor(self):
        with tempfile.TemporaryDirectory() as td:
            store = SaveStore(td)
            lcd, btn, led, net = FakeLCD(), FakeIrqBtn(), FakeLed(), FakeNet()
            app = PetApp(lcd, store, btn, led, net, base_dir=td)
            app.step(0)
            self.assertEqual(app.cursor_idx, 0)

            # Fast double-click edges captured by IRQ between slow render frames
            btn.queued = [(True, 100), (False, 160), (True, 230), (False, 290)]
            btn.pressed = False
            app.step(320)
            app.step(800)

            self.assertEqual(app.cursor_idx, 0)
            self.assertEqual(app.pet.age_sec, 60)  # egg shake triggered immediately
            self.assertEqual(app._effect_icon, "heart")


if __name__ == "__main__":
    unittest.main()
