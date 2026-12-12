import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pet"))
from pet_state import PetState  # noqa: E402
from renderer import POOP_SLOTS, Renderer  # noqa: E402


class FakeLCD:
    def __init__(self):
        self.calls = []

    def fill(self, color):
        self.calls.append(("fill", color))

    def drawRect(self, x, y, w, h, color, border=1, fillcolor=None):
        self.calls.append(("rect", x, y, w, h))

    def printStr(self, text, x, y, color, size=1):
        self.calls.append(("str", text, x, y, size))

    def write_buf(self, buf, x, y, w, h):
        assert len(buf) == w * h * 2
        assert 0 <= x and x + w <= 240
        assert 0 <= y and y + h <= 240
        self.calls.append(("buf", x, y, w, h))


class TestRenderer(unittest.TestCase):
    def test_reuses_single_buffer_and_skips_redundant_redraws(self):
        lcd = FakeLCD()
        r = Renderer(lcd)
        buf_id = id(r._buf)
        pet = PetState({"stage": 1, "species": "baby_blob", "poop_count": 2})

        r.render_main(pet, cursor_idx=0, anim_frame=0, effect_icon="", is_night=False, wifi_online=True, time_str="12:30")
        first_count = len(lcd.calls)
        self.assertGreater(first_count, 5)
        self.assertEqual(id(r._buf), buf_id)

        # Identical second frame should issue zero LCD calls
        lcd.calls.clear()
        r.render_main(pet, cursor_idx=0, anim_frame=0, effect_icon="", is_night=False, wifi_online=True, time_str="12:30")
        self.assertEqual(len(lcd.calls), 0)

        # Changing only cursor redraws bottom cells, not full screen fill
        r.render_main(pet, cursor_idx=2, anim_frame=0, effect_icon="", is_night=False, wifi_online=True, time_str="12:30")
        self.assertFalse(any(c[0] == "fill" for c in lcd.calls))
        self.assertGreater(len(lcd.calls), 0)

    def test_detail_and_ap_setup_views_render_cleanly(self):
        lcd = FakeLCD()
        r = Renderer(lcd)
        pet = PetState({"stage": 3, "species": "star_cat", "age_sec": 180000, "pokedex": ["star_cat"]})

        r.render_detail(pet, ip="192.168.3.24", wifi_online=True)
        texts = [c[1] for c in lcd.calls if c[0] == "str"]
        self.assertTrue(any("STAR CAT" in t for t in texts))
        self.assertTrue(any("192.168.3.24" in t for t in texts))
        self.assertTrue(any("DEX 1/4" in t for t in texts))

        lcd.calls.clear()
        r.render_ap_setup("pyPet-Setup", "192.168.4.1")
        ap_texts = [c[1] for c in lcd.calls if c[0] == "str"]
        self.assertTrue(any("pyPet-Setup" in t for t in ap_texts))
        self.assertTrue(any("192.168.4.1" in t for t in ap_texts))

    def test_poop_slots_do_not_overlap_pet_sprite_and_stay_in_bounds(self):
        self.assertEqual(len(POOP_SLOTS), 3)
        for px, py in POOP_SLOTS:
            self.assertGreaterEqual(px, 0)
            self.assertLessEqual(px + 32, 240)
            self.assertGreaterEqual(py, 0)
            self.assertLessEqual(py + 32, 240)
            # Pet sprite occupies x=[80, 160)
            self.assertTrue(px + 32 <= 80 or px >= 160, f"Poop slot {(px, py)} overlaps pet [80, 160)")

    def test_top_bar_redraws_on_hygiene_energy_and_empty_time_fallback(self):
        lcd = FakeLCD()
        r = Renderer(lcd)
        pet = PetState({"stage": 1, "species": "baby_blob", "hunger": 50, "mood": 50, "hygiene": 25, "energy": 25})

        r.render_main(pet, cursor_idx=0, anim_frame=0, effect_icon="", is_night=False, wifi_online=True, time_str="")
        texts = [c[1] for c in lcd.calls if c[0] == "str"]
        self.assertIn("--:--", texts)

        # Changing only hygiene (across <25 boundary) triggers top-bar redraw
        lcd.calls.clear()
        pet.hygiene = 24
        r.render_main(pet, cursor_idx=0, anim_frame=0, effect_icon="", is_night=False, wifi_online=True, time_str="")
        self.assertGreater(len(lcd.calls), 0)

        # Changing only energy triggers top-bar redraw
        lcd.calls.clear()
        pet.energy = 24
        r.render_main(pet, cursor_idx=0, anim_frame=0, effect_icon="", is_night=False, wifi_online=True, time_str="")
        self.assertGreater(len(lcd.calls), 0)


if __name__ == "__main__":
    unittest.main()
