"""pyPet main loop coordinator and ESP32-C3 hardware entry point."""
import gc
import time

from input_hal import (
    ButtonFSM,
    EVT_DOUBLE,
    EVT_LONG,
    EVT_SHORT,
    EVT_VERY_LONG,
    HardwareButton,
    HardwareLed,
    LedPatternFSM,
)
from net_web import AP_IP, AP_SSID, NetManager, WebRouter
from pet_state import ACTIONS, PetState, is_night_hour
from renderer import Renderer
from storage import SaveStore, save_wifi_config

SAVE_DEBOUNCE_MS = 3000
AUTO_SAVE_MS = 900000  # 15 min
EFFECT_DURATION_MS = 1800
ANIM_PERIOD_MS = 450


class PetApp:
    """Coordinates input, pet simulation, persistence, rendering, and networking."""

    def __init__(self, lcd, store, btn_hal, led_hal, net_mgr=None, base_dir="/"):
        self.store = store
        self.btn_hal = btn_hal
        self.led_hal = led_hal
        self.btn_fsm = ButtonFSM()
        self.led_fsm = LedPatternFSM()
        self.renderer = Renderer(lcd)

        loaded, src = self.store.load()
        self.pet = PetState.from_dict(loaded) if loaded is not None else PetState()
        self.load_source = src

        self.cursor_idx = 0
        self.view = "main"  # "main" | "detail" | "ap_setup"
        self.anim_frame = 0
        self._effect_icon = ""
        self._effect_until = 0

        self._last_tick_ms = None
        self._last_anim_ms = 0
        self._last_save_ms = 0
        self._dirty_since = -1
        self._now_ms = 0

        self.net = net_mgr
        if self.net is None:
            router = WebRouter(
                self.pet,
                on_mutation=lambda eff, imm: self.on_web_mutation(eff, imm, self._now_ms),
                get_net_info=lambda: (self.net.ip, self.net.wifi_online, self.net.ntp_synced),
                on_save_wifi=lambda s, p: save_wifi_config(s, p, base_dir),
            )
            self.net = NetManager(self.pet, router, base_dir=base_dir)

    def _mark_dirty(self, now_ms, immediate=False):
        if immediate:
            self.store.save(self.pet.to_dict())
            self._last_save_ms = now_ms
            self._dirty_since = -1
        elif self._dirty_since < 0:
            self._dirty_since = now_ms

    def _trigger_effect(self, icon, now_ms, flash_led=True):
        if icon:
            self._effect_icon = icon
            self._effect_until = _ticks_add(now_ms, EFFECT_DURATION_MS)
        if flash_led:
            self.led_fsm.trigger_event_flash(now_ms)

    def on_web_mutation(self, effect, immediate, now_ms):
        """Handle a state mutation initiated from the HTTP dashboard."""
        self._trigger_effect(effect, now_ms, flash_led=True)
        self._mark_dirty(now_ms, immediate=immediate)

    def _handle_button(self, evt, now_ms, time_label, epoch):
        if evt is None:
            return
        if evt == EVT_VERY_LONG:
            self._mark_dirty(now_ms, immediate=True)
            self.net.enter_ap_setup(now_ms)
            self.view = "ap_setup"
            return

        if self.view == "ap_setup":
            if evt == EVT_LONG:
                self.net.exit_ap_setup(now_ms)
                self.view = "main"
            return

        if evt == EVT_LONG:
            self.view = "detail" if self.view == "main" else "main"
            return

        if self.view == "detail":
            if evt in (EVT_SHORT, EVT_DOUBLE):
                self.view = "main"
            return

        if evt == EVT_SHORT:
            self.cursor_idx = (self.cursor_idx + 1) % len(ACTIONS)
        elif evt == EVT_DOUBLE:
            action = ACTIONS[self.cursor_idx]
            res = self.pet.perform_action(action, now_epoch=epoch, time_label=time_label)
            self._trigger_effect(res["effect"], now_ms, flash_led=res["ok"])
            if res["changed"]:
                self._mark_dirty(now_ms, immediate=res["evolved"])

    def step(self, now_ms):
        """Execute one non-blocking 50ms coordinator tick."""
        self._now_ms = now_ms
        if self._last_tick_ms is None:
            self._last_tick_ms = now_ms
            self._last_anim_ms = now_ms
            self._last_save_ms = now_ms
            self.net.start_background(now_ms)

        net_evt = self.net.poll(now_ms)
        local_hour, time_str, epoch = self.net.local_time_info()
        if net_evt.get("ap_exited") and self.view == "ap_setup":
            self.view = "main"
        if net_evt.get("ntp_just_synced"):
            hib = self.pet.apply_hibernation(epoch, time_label=time_str)
            if hib["applied"]:
                self._trigger_effect("heart", now_ms, flash_led=True)
                self._mark_dirty(now_ms, immediate=True)
            if self.pet.sync_day_night(local_hour, time_label=time_str):
                self._mark_dirty(now_ms, immediate=False)

        if hasattr(self.btn_hal, "drain_samples"):
            samples = self.btn_hal.drain_samples(now_ms)
        else:
            samples = ((self.btn_hal.is_pressed(), now_ms),)
        for evt in self.btn_fsm.update_many(samples):
            self._handle_button(evt, now_ms, time_str, epoch)

        elapsed_ms = _ticks_diff(now_ms, self._last_tick_ms)
        if elapsed_ms >= 1000:
            dt_sec = elapsed_ms // 1000
            self._last_tick_ms = _ticks_add(self._last_tick_ms, dt_sec * 1000)
            if self.pet.sync_day_night(local_hour, time_label=time_str):
                self._mark_dirty(now_ms, immediate=False)
            t_res = self.pet.tick(dt_sec, local_hour=local_hour, now_epoch=epoch, time_label=time_str)
            if t_res["evolved"]:
                self._trigger_effect("heart", now_ms, flash_led=True)
                self._mark_dirty(now_ms, immediate=True)
            elif t_res["sick_triggered"]:
                self._mark_dirty(now_ms, immediate=True)

        if self._dirty_since >= 0 and _ticks_diff(now_ms, self._dirty_since) >= SAVE_DEBOUNCE_MS:
            self._mark_dirty(now_ms, immediate=True)
        elif _ticks_diff(now_ms, self._last_save_ms) >= AUTO_SAVE_MS:
            self._mark_dirty(now_ms, immediate=True)

        if _ticks_diff(now_ms, self._last_anim_ms) >= ANIM_PERIOD_MS:
            self._last_anim_ms = now_ms
            self.anim_frame ^= 1

        if self._effect_icon and _ticks_diff(now_ms, self._effect_until) >= 0:
            self._effect_icon = ""

        alert = self.pet.sick or (self.pet.stage > 0 and self.pet.hunger < 15)
        self.led_hal.set(self.led_fsm.update(now_ms, ap_setup=self.net.ap_active, alert=alert))

        if self.view == "ap_setup":
            self.renderer.render_ap_setup(AP_SSID, AP_IP)
        elif self.view == "detail":
            self.renderer.render_detail(self.pet, self.net.ip, self.net.wifi_online)
        else:
            self.renderer.render_main(
                self.pet,
                self.cursor_idx,
                self.anim_frame,
                self._effect_icon,
                is_night_hour(local_hour),
                self.net.wifi_online,
                time_str,
            )


def _ticks_ms():
    if hasattr(time, "ticks_ms"):
        return time.ticks_ms()
    return int(time.time() * 1000)


def _ticks_diff(a, b):
    if hasattr(time, "ticks_diff"):
        return time.ticks_diff(a, b)
    return a - b


def _ticks_add(a, delta):
    if hasattr(time, "ticks_add"):
        return time.ticks_add(a, delta)
    return a + delta


def _sleep_ms(ms):
    if hasattr(time, "sleep_ms"):
        time.sleep_ms(ms)
    else:
        time.sleep(ms / 1000.0)


def run():
    """Hardware entry point for ESP32-C3 with delayed WDT and GC safeguard."""
    import tftlcd
    from machine import WDT

    lcd = tftlcd.LCD15(portrait=1)
    store = SaveStore("/")
    gc.collect()
    btn = HardwareButton(9)
    app = PetApp(lcd, store, btn, HardwareLed(2), base_dir="/")
    print("pyPet boot ok; save=" + app.load_source + " species=" + app.pet.species)

    wdt = None
    start_ms = _ticks_ms()
    try:
        while True:
            try:
                now = _ticks_ms()
                app.step(now)
                if wdt is None and _ticks_diff(now, start_ms) >= 2000:
                    wdt = WDT(timeout=60000)
                if wdt is not None:
                    wdt.feed()
                if hasattr(gc, "mem_free") and gc.mem_free() < 25000:
                    gc.collect()
            except Exception as e:
                print("pyPet loop err:", e)
                gc.collect()
            _sleep_ms(15)
    finally:
        btn.deinit()


if __name__ == "__main__":
    run()
