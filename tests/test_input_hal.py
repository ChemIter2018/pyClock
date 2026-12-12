import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pet"))
from input_hal import (  # noqa: E402
    ButtonFSM,
    EVT_DOUBLE,
    EVT_LONG,
    EVT_SHORT,
    EVT_VERY_LONG,
    LedPatternFSM,
)


class TestInputHal(unittest.TestCase):
    def test_short_click_emits_after_double_window(self):
        b = ButtonFSM()
        self.assertIsNone(b.update(True, 0))
        self.assertIsNone(b.update(True, 40))   # debounced pressed
        self.assertIsNone(b.update(False, 120)) # bounce start
        self.assertIsNone(b.update(False, 160)) # debounced released -> pending short
        self.assertIsNone(b.update(False, 450)) # still inside 350ms window
        self.assertEqual(b.update(False, 520), EVT_SHORT)
        self.assertIsNone(b.update(False, 600))

    def test_double_click_emits_immediately_on_second_release(self):
        b = ButtonFSM()
        b.update(True, 0); b.update(True, 40)
        b.update(False, 100); b.update(False, 140)
        b.update(True, 220); b.update(True, 260)
        b.update(False, 320)
        self.assertEqual(b.update(False, 360), EVT_DOUBLE)
        self.assertIsNone(b.update(False, 800))

    def test_long_press_1000ms_to_5999ms(self):
        b = ButtonFSM()
        b.update(True, 0); b.update(True, 40)
        self.assertIsNone(b.update(True, 1500))
        b.update(False, 1600)
        self.assertEqual(b.update(False, 1640), EVT_LONG)

    def test_very_long_press_fires_immediately_at_6000ms_and_suppresses_release(self):
        b = ButtonFSM()
        b.update(True, 0); b.update(True, 40)
        self.assertIsNone(b.update(True, 5999))
        self.assertEqual(b.update(True, 6040), EVT_VERY_LONG)
        self.assertIsNone(b.update(True, 6500))
        b.update(False, 6600)
        self.assertIsNone(b.update(False, 6650))

    def test_led_priority_ap_over_flash_over_alert_over_off(self):
        led = LedPatternFSM()
        self.assertFalse(led.update(0, ap_setup=False, alert=False))
        self.assertTrue(led.update(50, ap_setup=False, alert=True))
        self.assertFalse(led.update(200, ap_setup=False, alert=True))

        led.trigger_event_flash(1000)
        self.assertTrue(led.update(1050, ap_setup=False, alert=False))
        self.assertFalse(led.update(1150, ap_setup=False, alert=False))
        self.assertTrue(led.update(1260, ap_setup=False, alert=False))
        self.assertFalse(led.update(1500, ap_setup=False, alert=False))

        # AP setup overrides everything with 200ms toggle
        self.assertTrue(led.update(0, ap_setup=True, alert=False))
        self.assertFalse(led.update(210, ap_setup=True, alert=False))

    def test_ticks_diff_wraparound_and_negative_dt_led_guard(self):
        mask = (1 << 30) - 1
        half = 1 << 29

        def fake_ticks_diff(a, b):
            return ((a - b + half) & mask) - half

        with mock.patch.object(time, "ticks_diff", side_effect=fake_ticks_diff, create=True):
            b = ButtonFSM()
            base = (1 << 30) - 20
            self.assertIsNone(b.update(True, base))
            self.assertIsNone(b.update(True, (base + 40) & mask))
            self.assertIsNone(b.update(False, (base + 120) & mask))
            self.assertIsNone(b.update(False, (base + 160) & mask))
            self.assertEqual(b.update(False, (base + 520) & mask), EVT_SHORT)

            led = LedPatternFSM()
            led.trigger_event_flash((1 << 30) - 50)
            self.assertTrue(led.update(20, ap_setup=False, alert=False))   # dt = 70ms -> ON
            self.assertFalse(led.update(100, ap_setup=False, alert=False))  # dt = 150ms -> OFF
            self.assertTrue(led.update(210, ap_setup=False, alert=False))   # dt = 260ms -> ON
            self.assertFalse(led.update(450, ap_setup=False, alert=False))  # dt = 500ms -> expired

            # Negative dt must never lock the LED on
            led.trigger_event_flash(1000)
            self.assertFalse(led.update(900, ap_setup=False, alert=False))
            self.assertEqual(led._flash_start, -1)


if __name__ == "__main__":
    unittest.main()
