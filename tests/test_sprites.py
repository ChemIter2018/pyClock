import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pet"))
from sprites import ICONS, PALETTE_565, PALETTE_RGB, PET_SPRITES, rgb565_le  # noqa: E402

EXPECTED_SPECIES = ("egg", "baby_blob", "teen_hopper", "star_cat", "chubby_dino", "night_ghost", "chill_slime")
EXPECTED_ICONS = ("feed", "play", "clean", "heal", "sleep", "sun", "moon", "poop", "heart", "sick", "zzz", "wifi_on", "wifi_off")


class TestSprites(unittest.TestCase):
    def test_rgb565_little_endian_encoding(self):
        # Pure red (255,0,0) -> 0xF800 -> lo=0x00, hi=0xF8
        self.assertEqual(rgb565_le(255, 0, 0), (0x00, 0xF8))
        # Pure green (0,255,0) -> 0x07E0 -> lo=0xE0, hi=0x07
        self.assertEqual(rgb565_le(0, 255, 0), (0xE0, 0x07))
        # Pure blue (0,0,255) -> 0x001F -> lo=0x1F, hi=0x00
        self.assertEqual(rgb565_le(0, 0, 255), (0x1F, 0x00))

    def test_all_pet_sprites_are_20x20_with_valid_palette_keys(self):
        for sp in EXPECTED_SPECIES:
            self.assertIn(sp, PET_SPRITES)
            frames = PET_SPRITES[sp]
            self.assertEqual(len(frames), 2, f"{sp} should have 2 frames")
            for fi, grid in enumerate(frames):
                self.assertEqual(len(grid), 20, f"{sp}[{fi}] row count")
                for ri, row in enumerate(grid):
                    self.assertEqual(len(row), 20, f"{sp}[{fi}] row {ri} len")
                    for ch in row:
                        self.assertTrue(ch == "0" or ch in PALETTE_565, f"invalid key {ch!r} in {sp}")

    def test_all_icons_are_16x16_with_valid_palette_keys(self):
        for name in EXPECTED_ICONS:
            self.assertIn(name, ICONS)
            grid = ICONS[name]
            self.assertEqual(len(grid), 16, f"{name} row count")
            for ri, row in enumerate(grid):
                self.assertEqual(len(row), 16, f"{name} row {ri} len")
                for ch in row:
                    self.assertTrue(ch == "0" or ch in PALETTE_565, f"invalid key {ch!r} in {name}")
        self.assertEqual(set(PALETTE_RGB.keys()), set(PALETTE_565.keys()))


if __name__ == "__main__":
    unittest.main()
