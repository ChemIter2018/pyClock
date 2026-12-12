import os
import sys
import unittest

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


if __name__ == "__main__":
    unittest.main()
