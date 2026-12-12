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

    def printStr(self, text, x, y, color, size=1, backcolor=None):
        self.calls.append(("str", text, x, y, size, backcolor))

    def write_buf(self, buf, x, y, w, h):
        assert len(buf) == w * h * 2
        assert len(buf) <= 7680, f"exceeds ESP32-C3 SPI limit: {len(buf)}"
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

    def test_render_main_draws_pet_in_spi_safe_strips_without_draw_rect(self):
        lcd = FakeLCD()
        r = Renderer(lcd)
        pet = PetState({"stage": 1, "species": "baby_blob"})

        r.render_main(pet, cursor_idx=0, anim_frame=0, effect_icon="", is_night=False, wifi_online=True, time_str="12:30")
        self.assertFalse(any(c[0] == "rect" for c in lcd.calls))
        # Pet sprite at anim_frame=0 sits at x=80, y=84, w=80, h=80 (split into <=7680B strips)
        pet_strips = [c for c in lcd.calls if c[0] == "buf" and c[1] == 80 and c[3] == 80 and c[2] >= 84 and c[2] + c[4] <= 164]
        self.assertGreaterEqual(len(pet_strips), 2)
        cur_y = 84
        total_h = 0
        for _, x, y, w, h in pet_strips:
            self.assertEqual((x, w), (80, 80))
            self.assertEqual(y, cur_y)
            self.assertLessEqual(w * h * 2, 7680)
            cur_y += h
            total_h += h
        self.assertEqual(total_h, 80)

        # Top bar, detail, and ap_setup also avoid drawRect and pass backcolor to printStr
        top_strs = [c for c in lcd.calls if c[0] == "str"]
        self.assertTrue(all(c[5] is not None for c in top_strs))

        lcd.calls.clear()
        r.render_detail(pet, ip="192.168.1.2", wifi_online=True)
        self.assertFalse(any(c[0] == "rect" for c in lcd.calls))
        detail_strs = [c for c in lcd.calls if c[0] == "str"]
        self.assertTrue(len(detail_strs) > 0 and all(c[5] is not None for c in detail_strs))

        lcd.calls.clear()
        r.render_ap_setup("pyPet-Setup", "192.168.4.1")
        self.assertFalse(any(c[0] == "rect" for c in lcd.calls))
        ap_strs = [c for c in lcd.calls if c[0] == "str"]
        self.assertTrue(len(ap_strs) > 0 and all(c[5] is not None for c in ap_strs))


if __name__ == "__main__":
    unittest.main()
