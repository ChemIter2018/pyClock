"""Debounced single-button FSM and non-blocking LED pattern controller."""
import time

EVT_SHORT = "SHORT_CLICK"
EVT_DOUBLE = "DOUBLE_CLICK"
EVT_LONG = "LONG_PRESS"
EVT_VERY_LONG = "VERY_LONG_PRESS"


def _ticks_ms():
    if hasattr(time, "ticks_ms"):
        return time.ticks_ms()
    return int(time.time() * 1000)


def _ticks_diff(a, b):
    if hasattr(time, "ticks_diff"):
        return time.ticks_diff(a, b)
    return a - b


class ButtonFSM:
    """State machine turning raw button samples/edges into debounced click/hold events."""

    def __init__(self, debounce_ms=20, double_ms=400, long_ms=1000, very_long_ms=6000):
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

    def _settle_state(self, target_state, edge_ms):
        self._stable = target_state
        if target_state:
            self._press_start = edge_ms
            self._suppress_release = False
            return None

        if self._suppress_release:
            self._suppress_release = False
            return None
        held = _ticks_diff(edge_ms, self._press_start)
        if held >= self.long_ms:
            self._pending_short = False
            return EVT_LONG
        if self._pending_short:
            self._pending_short = False
            return EVT_DOUBLE
        self._pending_short = True
        self._pending_since = edge_ms
        return None

    def update(self, is_pressed, now_ms):
        """Advance FSM with current pressed state and timestamp (ms); return event or None."""
        pressed = bool(is_pressed)
        evt = None

        if pressed != self._raw:
            if self._raw != self._stable and _ticks_diff(now_ms, self._raw_since) >= self.debounce_ms:
                evt = self._settle_state(self._raw, self._raw_since)
                if self._stable and not self._suppress_release:
                    if _ticks_diff(now_ms, self._press_start) >= self.very_long_ms:
                        self._suppress_release = True
                        self._pending_short = False
                        evt = EVT_VERY_LONG
            if (
                evt is None
                and pressed
                and self._pending_short
                and not self._stable
                and _ticks_diff(now_ms, self._pending_since) >= self.double_ms
            ):
                self._pending_short = False
                evt = EVT_SHORT
            self._raw = pressed
            self._raw_since = now_ms
            if evt is not None:
                return evt

        if pressed != self._stable and _ticks_diff(now_ms, self._raw_since) >= self.debounce_ms:
            evt = self._settle_state(pressed, self._raw_since)
            if evt is not None:
                return evt

        if self._stable and not self._suppress_release:
            if _ticks_diff(now_ms, self._press_start) >= self.very_long_ms:
                self._suppress_release = True
                self._pending_short = False
                return EVT_VERY_LONG

        if self._pending_short and not self._stable and not self._raw:
            if _ticks_diff(now_ms, self._pending_since) >= self.double_ms:
                self._pending_short = False
                return EVT_SHORT

        return None

    def update_many(self, samples):
        """Feed an iterable of (is_pressed, ts_ms) samples and return list of emitted events."""
        events = []
        for pressed, ts_ms in samples:
            evt = self.update(pressed, ts_ms)
            if evt is not None:
                events.append(evt)
        return events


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
    """Active-low GPIO button wrapper with internal pull-up and edge IRQ capture."""

    def __init__(self, pin_num=9, ticks_fn=None):
        from machine import Pin

        self._pin = Pin(pin_num, Pin.IN, Pin.PULL_UP)
        self._ticks_fn = ticks_fn or _ticks_ms
        self._use_hw_clock = ticks_fn is None and hasattr(time, "ticks_ms")
        self._events = []
        try:
            self._pin.irq(trigger=Pin.IRQ_FALLING | Pin.IRQ_RISING, handler=self._on_edge)
        except Exception:
            pass

    def _on_edge(self, pin):
        pressed = pin.value() == 0
        evts = self._events
        if evts and evts[-1][0] == pressed:
            return
        if len(evts) >= 32:
            evts.pop(0)
        evts.append((pressed, self._ticks_fn()))

    def is_pressed(self):
        """Return True when the physical button is pressed (active-low)."""
        return self._pin.value() == 0

    def drain_samples(self, now_ms=None):
        """Return queued IRQ edge samples plus current state with monotonic timestamps."""
        evts = self._events
        self._events = []
        if now_ms is None:
            ts = self._ticks_fn()
        else:
            ts = now_ms
            if self._use_hw_clock:
                cur = self._ticks_fn()
                if _ticks_diff(cur, ts) > 0:
                    ts = cur
        if evts and _ticks_diff(ts, evts[-1][1]) < 0:
            ts = evts[-1][1]
        evts.append((self.is_pressed(), ts))
        return evts

    def deinit(self):
        """Detach GPIO IRQ handler cleanly."""
        try:
            self._pin.irq(handler=None)
        except Exception:
            pass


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
