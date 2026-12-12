"""Debounced single-button FSM and non-blocking LED pattern controller."""
import time

EVT_SHORT = "SHORT_CLICK"
EVT_DOUBLE = "DOUBLE_CLICK"
EVT_LONG = "LONG_PRESS"
EVT_VERY_LONG = "VERY_LONG_PRESS"


def _ticks_diff(a, b):
    if hasattr(time, "ticks_diff"):
        return time.ticks_diff(a, b)
    return a - b


class ButtonFSM:
    """State machine turning raw button samples into debounced click/hold events."""

    def __init__(self, debounce_ms=30, double_ms=350, long_ms=1000, very_long_ms=6000):
        self.debounce_ms = debounce_ms
        self.double_ms = double_ms
        self.long_ms = long_ms
        self.very_long_ms = very_long_ms

        self._raw = False
        self._raw_since = 0
        self._stable = False
        self._press_start = 0
        self._suppress_release = False
        self._pending_short = False
        self._pending_since = 0

    def update(self, is_pressed, now_ms):
        """Advance FSM with current pressed state and timestamp (ms); return event or None."""
        pressed = bool(is_pressed)
        if pressed != self._raw:
            self._raw = pressed
            self._raw_since = now_ms

        if pressed != self._stable and _ticks_diff(now_ms, self._raw_since) >= self.debounce_ms:
            self._stable = pressed
            if pressed:
                self._press_start = now_ms
                self._suppress_release = False
            else:
                if self._suppress_release:
                    self._suppress_release = False
                    return None
                held = _ticks_diff(now_ms, self._press_start)
                if held >= self.long_ms:
                    self._pending_short = False
                    return EVT_LONG
                if self._pending_short:
                    self._pending_short = False
                    return EVT_DOUBLE
                self._pending_short = True
                self._pending_since = now_ms
                return None

        if self._stable and not self._suppress_release:
            if _ticks_diff(now_ms, self._press_start) >= self.very_long_ms:
                self._suppress_release = True
                self._pending_short = False
                return EVT_VERY_LONG

        if self._pending_short and not self._stable:
            if _ticks_diff(now_ms, self._pending_since) >= self.double_ms:
                self._pending_short = False
                return EVT_SHORT

        return None


class LedPatternFSM:
    """Non-blocking LED pattern scheduler with priority: AP_SETUP > EVENT_FLASH > ALERT > OFF."""

    def __init__(self):
        self._flash_start = -1

    def trigger_event_flash(self, now_ms):
        """Start a 2-blink event flash sequence at now_ms."""
        self._flash_start = now_ms

    def update(self, now_ms, ap_setup=False, alert=False):
        """Return desired LED boolean state for now_ms."""
        if ap_setup:
            return ((now_ms // 200) % 2) == 0
        if self._flash_start >= 0:
            dt = _ticks_diff(now_ms, self._flash_start)
            if 0 <= dt < 480:
                return (dt < 120) or (240 <= dt < 360)
            self._flash_start = -1
        if alert:
            return (now_ms % 3000) < 150
        return False


class HardwareButton:
    """Active-low GPIO button wrapper with internal pull-up."""

    def __init__(self, pin_num=9):
        from machine import Pin

        self._pin = Pin(pin_num, Pin.IN, Pin.PULL_UP)

    def is_pressed(self):
        """Return True when the physical button is pressed (active-low)."""
        return self._pin.value() == 0


class HardwareLed:
    """GPIO LED output wrapper that avoids redundant pin writes."""

    def __init__(self, pin_num=2):
        from machine import Pin

        self._pin = Pin(pin_num, Pin.OUT)
        self._last = None

    def set(self, on):
        """Set LED output state when it differs from the cached value."""
        val = 1 if on else 0
        if val != self._last:
            self._pin.value(val)
            self._last = val
