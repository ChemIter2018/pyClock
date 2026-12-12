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
    HardwareButton,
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

    def test_fast_double_click_edge_stream_without_redundant_polls_emits_double(self):
        # Simulates a crisp 60ms tap, 70ms gap, 60ms tap captured by GPIO IRQ during a slow render
        b = ButtonFSM()
        samples = [
            (True, 100),   # press 1 edge
            (False, 160),  # release 1 edge (60ms press)
            (True, 230),   # press 2 edge (70ms gap)
            (False, 290),  # release 2 edge (60ms press)
            (False, 320),  # poll after release 2
            (False, 800),  # later poll must not emit spurious short click
        ]
        events = b.update_many(samples)
        self.assertEqual(events, [EVT_DOUBLE])

    def test_second_press_near_double_window_edge_does_not_fire_short_during_debounce(self):
        # Release 1 at 100ms, press 2 starts at 480ms (inside 400ms window),
        # poll at 495ms is still debouncing press 2 and must NOT expire pending short.
        b = ButtonFSM(debounce_ms=20, double_ms=400)
        events = b.update_many(
            [
                (True, 0),
                (True, 30),
                (False, 100),
                (False, 130),
                (True, 480),
                (True, 495),   # only 15ms into press 2 debounce, 395ms after release 1
                (True, 505),   # 25ms -> press 2 stabilized at 505ms (> 100+400)
                (False, 560),
                (False, 590),
                (False, 1050),
            ]
        )
        self.assertEqual(events, [EVT_DOUBLE])

    def test_double_click_rejects_short_mechanical_bounce(self):
        b = ButtonFSM(debounce_ms=20, double_ms=400)
        events = b.update_many(
            [
                (True, 100),
                (False, 103),  # 3ms bounce
                (True, 106),
                (False, 170),  # release 1
                (True, 173),   # 3ms bounce
                (False, 176),
                (True, 250),   # press 2
                (False, 315),  # release 2
                (True, 318),   # 3ms bounce
                (False, 321),
                (False, 350),
                (False, 800),
            ]
        )
        self.assertEqual(events, [EVT_DOUBLE])

    def test_hardware_button_irq_drain_clamps_monotonic_and_dedups(self):
        class FakePin:
            IN = 1
            PULL_UP = 2
            IRQ_FALLING = 4
            IRQ_RISING = 8

            def __init__(self, num, mode, pull):
                self.val = 1
                self.handler = None
                self.trigger = None

            def value(self):
                return self.val

            def irq(self, trigger=0, handler=None):
                self.trigger = trigger
                self.handler = handler

        fake_machine = mock.MagicMock()
        fake_machine.Pin = FakePin
        clock = [100]

        with mock.patch.dict(sys.modules, {"machine": fake_machine}):
            hb = HardwareButton(9, ticks_fn=lambda: clock[0])
            pin = hb._pin
            self.assertEqual(pin.trigger, FakePin.IRQ_FALLING | FakePin.IRQ_RISING)
            self.assertIsNotNone(pin.handler)

            # Press, duplicate press bounce, release at t=160
            pin.val = 0
            clock[0] = 100
            pin.handler(pin)
            clock[0] = 102
            pin.handler(pin)  # duplicate state ignored
            pin.val = 1
            clock[0] = 160
            pin.handler(pin)

            # Even if caller passes slightly older now_ms (e.g. captured before net.poll),
            # drain_samples must never go backwards in time.
            samples = hb.drain_samples(150)
            self.assertEqual(samples, [(True, 100), (False, 160), (False, 160)])
            self.assertEqual(hb.drain_samples(200), [(False, 200)])

            hb.deinit()
            self.assertIsNone(pin.handler)


if __name__ == "__main__":
    unittest.main()
