# pyPet Retro Color Tamagotchi Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and deploy `pyPet`, a standalone retro color pixel Tamagotchi virtual pet for 01Studio pyClock (`ESP32-C3`), with offline-first single-button play, 4-stage branching evolution, crash-safe double-file LittleFS persistence, power-off hibernation, and optional background Wi-Fi (NTP UTC+8 day/night + mobile LAN web UI).

**Architecture:** All MicroPython board code lives in `pet/` (leaving official `code/` untouched), split into pure-Python domain/protocol modules (`pet_state.py`, `storage.py`, `input_hal.py`, `sprites.py`, `renderer.py`, `net_web.py`) coordinated by a single-threaded non-blocking loop in `pet/main.py`. Every pure module is TDD-verified on macOS using stdlib `unittest` (`python3 -m unittest`), visually previewed with `tools/preview_sprites.py`, and deployed with Raw-Paste flow-control and CRC32 verification via `tools/deploy_pet.py`.

**Tech Stack:** MicroPython v1.18 (`ESP32-C3`, `tftlcd.LCD15`, `machine.Pin`, `machine.WDT`, `network`, `usocket`, `select`, `ntptime`, `ubinascii`, `ujson`), CPython 3.14 (`unittest`, `zlib`, `struct`), `pyserial` (`miniforge3` Python 3.10 for board serial deployment).

## Global Constraints

- Hardware: 01Studio pyClock (`ESP32-C3-WROOM-02`, 4 MB Flash, 2 MB LittleFS VFS, no PSRAM, no battery, no buzzer, no touch, backlight hardwired to 3.3V, button `GPIO9` active-low `PULL_UP`, blue LED `GPIO2` active-high).
- Firmware: `01Studio-pyClock-2022-03-25-1.bin` (`MicroPython v1.18`, `tftlcd.LCD15(portrait=1)` uses little-endian RGB565 in `write_buf`, `ntptime.NTP_DELTA = 3155644800` sets RTC to UTC+8 Beijing time).
- Do NOT modify anything inside `code/` or `firmware/`.
- Never use bare `except:` anywhere in `pet/` — always use `except Exception:` so `KeyboardInterrupt` (`Ctrl-C`) remains usable for serial REPL debugging.
- MicroPython compatibility: `ujson.dumps` does not support `sort_keys=True`; use deterministic key ordering in `storage.py`. Avoid `typing` imports in `pet/` runtime files.
- Memory safety: reuse a single `bytearray(80 * 80 * 2)` (`12,800` bytes) in `renderer.py`; stream HTML in `<= 1024 B` chunks; call `gc.collect()` when `gc.mem_free() < 25000`.
- Persistence: double-file atomic saves (`/pet_save.json`, `/pet_save.bak`, `/pet_save.tmp`) with CRC32; compatible with `/wifi.json` and legacy `/wifi.txt`; AP setup never deletes pet save files.
- Night window is uniformly `23:00–06:59` (`hour >= 23 or hour < 7`).
- Permanent `pokedex` tracks the 4 adult species (`star_cat`, `chubby_dino`, `night_ghost`, `chill_slime`), displayed as `DEX X/4`.
- Button timings: `< 1000 ms` release enters `350 ms` double-click window (`DOUBLE_CLICK` vs `SHORT_CLICK`); `1000 <= t < 6000 ms` release emits `LONG_PRESS`; continuous hold `>= 6000 ms` immediately emits `VERY_LONG_PRESS` and suppresses release.
- Mac unit tests must run with `/opt/homebrew/bin/python3 -m unittest discover -s tests -v` (zero third-party test packages required).

---

## File Structure

- `pet/pet_state.py` — Pure-Python pet state model, 1-second tick decay/recovery, poop/sickness/non-lethal rules, 5 interactive actions, 4-stage evolution & adult branching, power-off hibernation, day/night sync, and JSON/API serialization.
- `pet/storage.py` — Deterministic JSON serializer, CRC32 checksum helper (MicroPython + CPython), crash-safe double-file `SaveStore`, and `wifi.json`/`wifi.txt` loader & saver.
- `pet/input_hal.py` — Debounced single-button timing state machine (`ButtonFSM`), non-blocking LED priority blinker (`LedPatternFSM`), and thin `machine.Pin` wrappers.
- `pet/sprites.py` — RGB565 little-endian color palette, 7 pixel monsters (20×20 × 2 frames each), and 16×16 UI/status icons.
- `pet/renderer.py` — Fixed-buffer RGB565 partial renderer (`Renderer`) for main stage, detail page, and AP setup page with dirty-region caching.
- `pet/net_web.py` — Pure-Python HTTP `WebRouter` + embedded mobile Chinese dashboard HTML, and MicroPython non-blocking `NetManager` (STA Wi-Fi, NTP UTC+8, 80-port `select.poll` server, 6s-triggered `pyPet-Setup` AP).
- `pet/boot.py` — Minimal boot script.
- `pet/main.py` — `PetApp` coordinator (injectable for tests) + hardware `run()` entry point with 2s delayed `WDT(timeout=60000)`.
- `tests/test_pet_state.py`, `tests/test_storage.py`, `tests/test_input_hal.py`, `tests/test_sprites.py`, `tests/test_renderer.py`, `tests/test_web_router.py`, `tests/test_main_loop.py` — Automated `unittest` suite.
- `tools/preview_sprites.py` — Pure-Python PNG contact-sheet generator for visual sprite review on macOS.
- `tools/deploy_pet.py` — Raw-Paste flow-controlled uploader and full CRC32 verifier for `/dev/cu.usbmodem1101`.

---

### Task 1: Core Pet State Machine (`pet/pet_state.py`)

**Files:**
- Create: `pet/__init__.py`
- Create: `pet/pet_state.py`
- Test: `tests/test_pet_state.py`

**Interfaces:**
- Consumes: Python stdlib only (`time` optional fallback).
- Produces:
  - Constants: `STAGE_NAMES`, `SPECIES_CN`, `SPECIES_EN`, `ADULT_SPECIES`, `ACTIONS = ("feed", "play", "clean", "heal", "sleep")`
  - Class `PetState`:
    - `PetState(data=None)`
    - `tick(dt_sec, local_hour=None, now_epoch=0, time_label="") -> dict` (returns `{"evolved": bool, "sick_triggered": bool, "dirty": bool}`)
    - `perform_action(action, now_epoch=0, time_label="") -> dict` (returns `{"ok": bool, "effect": str, "msg": str, "evolved": bool, "changed": bool}`)
    - `apply_hibernation(now_epoch, time_label="") -> dict` (returns `{"applied": bool, "offline_sec": int, "msg": str}`)
    - `sync_day_night(local_hour, time_label="") -> bool` (returns `True` if sleep state changed)
    - `rename(new_name) -> bool`
    - `new_egg(now_epoch=0, time_label="") -> None`
    - `debug_boost(seconds, now_epoch=0, time_label="") -> dict`
    - `next_evo_sec() -> int` (target `age_sec` for next stage, or `0` if adult)
    - `to_dict() -> dict`
    - `from_dict(cls, data) -> PetState`
    - `api_view(ip="", wifi_online=False, ntp_synced=False) -> dict`

- [ ] **Step 1: Write the failing tests in `tests/test_pet_state.py`**

```python
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pet"))
from pet_state import ADULT_SPECIES, PetState  # noqa: E402


class TestPetState(unittest.TestCase):
    def test_initial_egg_defaults(self):
        p = PetState()
        self.assertEqual(p.stage, 0)
        self.assertEqual(p.species, "egg")
        self.assertEqual(p.hunger, 80)
        self.assertEqual(p.mood, 80)
        self.assertEqual(p.hygiene, 90)
        self.assertEqual(p.energy, 90)
        self.assertEqual(p.poop_count, 0)
        self.assertFalse(p.sick)
        self.assertEqual(p.pokedex, [])

    def test_awake_and_sleep_decay_rates(self):
        p = PetState({"stage": 1, "species": "baby_blob", "hunger": 80, "mood": 80, "hygiene": 90, "energy": 50})
        p.tick(720)
        self.assertEqual(p.hunger, 79)
        p.tick(180)  # total 900s -> mood -1
        self.assertEqual(p.mood, 79)
        p.tick(180)  # total 1080s -> energy -1
        self.assertEqual(p.energy, 49)
        p.tick(120)  # total 1200s -> hygiene -1
        self.assertEqual(p.hygiene, 89)

        # Sleeping slows hunger/hygiene by 2x, pauses mood, recovers energy +1 per 360s
        p.sleeping = True
        p.tick(1440)
        self.assertEqual(p.hunger, 78)
        self.assertEqual(p.mood, 79)
        self.assertEqual(p.energy, 53)

    def test_poop_doubles_mood_decay_and_triggers_non_lethal_sickness(self):
        p = PetState({"stage": 1, "species": "baby_blob", "hunger": 80, "mood": 80, "hygiene": 90, "energy": 90})
        # 3 feeds generate 1 poop
        for _ in range(3):
            p.perform_action("feed")
        self.assertEqual(p.poop_count, 1)

        # With poop > 0, mood drops 1 per 450s
        start_mood = p.mood
        p.tick(450)
        self.assertEqual(p.mood, start_mood - 1)

        # 3 poops trigger sickness and exactly 1 care_mistake
        p.poop_count = 2
        res = p.tick(14400)
        self.assertEqual(p.poop_count, 3)
        self.assertTrue(p.sick)
        self.assertTrue(res["sick_triggered"])
        self.assertEqual(p.care_mistakes, 1)

        # Staying sick does not double-count care_mistakes and stats clamp at 0
        p.tick(200000)
        self.assertEqual(p.care_mistakes, 1)
        self.assertEqual(p.hunger, 0)
        self.assertEqual(p.mood, 0)
        self.assertEqual(p.hygiene, 0)
        self.assertEqual(p.energy, 0)

    def test_low_stat_for_30_min_triggers_sickness_and_heal_recovers(self):
        p = PetState({"stage": 1, "species": "baby_blob", "hunger": 10, "mood": 60, "hygiene": 10, "energy": 60})
        p.tick(1799)
        self.assertFalse(p.sick)
        res = p.tick(1)
        self.assertTrue(p.sick)
        self.assertTrue(res["sick_triggered"])
        self.assertEqual(p.care_mistakes, 1)

        # Play refused while sick
        play_res = p.perform_action("play")
        self.assertFalse(play_res["ok"])
        self.assertEqual(play_res["effect"], "sick")

        # Heal clears sick and lifts hygiene floor to 30
        heal_res = p.perform_action("heal")
        self.assertTrue(heal_res["ok"])
        self.assertFalse(p.sick)
        self.assertGreaterEqual(p.hygiene, 30)

    def test_egg_shake_and_four_adult_evolution_branches(self):
        # Egg hatches at 600s; feed/play shake adds 60s
        egg = PetState()
        for _ in range(10):
            egg.perform_action("feed")
        self.assertEqual(egg.stage, 1)
        self.assertEqual(egg.species, "baby_blob")
        self.assertEqual(egg.pokedex, [])

        # Branch 1: night_ghost
        g = PetState({"stage": 2, "species": "teen_hopper", "age_sec": 172790, "night_awake_sec": 14400})
        g.tick(10)
        self.assertEqual(g.stage, 3)
        self.assertEqual(g.species, "night_ghost")
        self.assertEqual(g.pokedex, ["night_ghost"])

        # Branch 2: star_cat
        c = PetState({"stage": 2, "species": "teen_hopper", "age_sec": 172790, "care_mistakes": 2, "play_count": 8, "feed_count": 8})
        c.tick(10)
        self.assertEqual(c.species, "star_cat")

        # Branch 3: chubby_dino
        d = PetState({"stage": 2, "species": "teen_hopper", "age_sec": 172790, "care_mistakes": 4, "play_count": 3, "feed_count": 9})
        d.tick(10)
        self.assertEqual(d.species, "chubby_dino")

        # Branch 4: chill_slime fallback
        s = PetState({"stage": 2, "species": "teen_hopper", "age_sec": 172790, "care_mistakes": 6, "play_count": 1, "feed_count": 1})
        s.tick(10)
        self.assertEqual(s.species, "chill_slime")
        for sp in ("night_ghost", "star_cat", "chubby_dino", "chill_slime"):
            self.assertIn(sp, ADULT_SPECIES)

    def test_new_egg_preserves_pokedex(self):
        p = PetState({"stage": 3, "species": "star_cat", "age_sec": 200000, "pokedex": ["star_cat"], "care_mistakes": 3})
        p.new_egg(now_epoch=1000)
        self.assertEqual(p.stage, 0)
        self.assertEqual(p.species, "egg")
        self.assertEqual(p.age_sec, 0)
        self.assertEqual(p.care_mistakes, 0)
        self.assertEqual(p.pokedex, ["star_cat"])

    def test_hibernation_protects_low_stats_and_applies_once(self):
        # Normal stats: gentle decrease with floors
        p = PetState({"stage": 1, "species": "baby_blob", "hunger": 60, "mood": 50, "energy": 60, "last_epoch": 10000})
        res = p.apply_hibernation(10000 + 86400)  # 24h offline
        self.assertTrue(res["applied"])
        self.assertEqual(p.hunger, 50)
        self.assertEqual(p.mood, 35)
        self.assertEqual(p.energy, 80)
        self.assertEqual(p.poop_count, 0)
        self.assertFalse(p.sick)

        # Already low stats: do NOT raise or lower past original value
        low = PetState({"stage": 1, "species": "baby_blob", "hunger": 20, "mood": 15, "last_epoch": 10000})
        low.apply_hibernation(10000 + 86400)
        self.assertEqual(low.hunger, 20)
        self.assertEqual(low.mood, 15)

    def test_day_night_auto_sleep_and_manual_override(self):
        p = PetState({"stage": 1, "species": "baby_blob"})
        # Cross into night (23:00) -> auto sleep
        self.assertTrue(p.sync_day_night(23))
        self.assertTrue(p.sleeping)
        # User manually wakes pet during night -> stays awake and tracks night_awake_sec
        p.perform_action("sleep")
        self.assertFalse(p.sleeping)
        self.assertFalse(p.sync_day_night(23))
        p.tick(120, local_hour=23)
        self.assertEqual(p.night_awake_sec, 120)
        # Crossing into day (07:00) clears manual override and wakes pet
        p.sleeping = True
        self.assertTrue(p.sync_day_night(7))
        self.assertFalse(p.sleeping)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `/opt/homebrew/bin/python3 -m unittest tests/test_pet_state.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'pet_state'`

- [ ] **Step 3: Write `pet/__init__.py` and `pet/pet_state.py`**

Create empty `pet/__init__.py`, then create `pet/pet_state.py`:

```python
"""Core virtual pet state machine (MicroPython + CPython compatible)."""

ACTIONS = ("feed", "play", "clean", "heal", "sleep")

ADULT_SPECIES = ("star_cat", "chubby_dino", "night_ghost", "chill_slime")

STAGE_NAMES = {
    0: "蛋阶段",
    1: "幼体期",
    2: "成长期",
    3: "成年期",
}

SPECIES_CN = {
    "egg": "神秘蛋",
    "baby_blob": "小软团",
    "teen_hopper": "跳跳兽",
    "star_cat": "元气猫猫兽",
    "chubby_dino": "贪吃胖龙",
    "night_ghost": "熬夜小幽灵",
    "chill_slime": "佛系史莱姆",
}

SPECIES_EN = {
    "egg": "EGG",
    "baby_blob": "BLOB",
    "teen_hopper": "HOPPER",
    "star_cat": "STAR CAT",
    "chubby_dino": "DINO",
    "night_ghost": "GHOST",
    "chill_slime": "SLIME",
}

STAGE_THRESHOLDS = (600, 28800, 172800)  # 10m, 8h, 48h


def _clamp(val, lo=0, hi=100):
    if val < lo:
        return lo
    if val > hi:
        return hi
    return int(val)


def is_night_hour(hour):
    if hour is None:
        return False
    return hour >= 23 or hour < 7


class PetState:
    def __init__(self, data=None):
        d = data or {}
        self.name = str(d.get("name", "小团子"))[:16] or "小团子"
        self.stage = int(d.get("stage", 0))
        self.species = str(d.get("species", "egg"))
        self.age_sec = int(d.get("age_sec", 0))
        self.hunger = _clamp(d.get("hunger", 80))
        self.mood = _clamp(d.get("mood", 80))
        self.hygiene = _clamp(d.get("hygiene", 90))
        self.energy = _clamp(d.get("energy", 90))
        self.poop_count = _clamp(d.get("poop_count", 0), 0, 3)
        self.sick = bool(d.get("sick", False))
        self.sleeping = bool(d.get("sleeping", False))
        self.low_stat_sec = int(d.get("low_stat_sec", 0))
        self.feeds_since_poop = int(d.get("feeds_since_poop", 0))
        self.care_mistakes = int(d.get("care_mistakes", 0))
        self.feed_count = int(d.get("feed_count", 0))
        self.play_count = int(d.get("play_count", 0))
        self.night_awake_sec = int(d.get("night_awake_sec", 0))
        self.pokedex = [s for s in d.get("pokedex", []) if s in ADULT_SPECIES]
        self.last_epoch = int(d.get("last_epoch", 0))
        self.logs = list(d.get("logs", []))[-8:]

        # Transient runtime accumulators (not persisted; sub-step remainders)
        self._acc_hunger = 0
        self._acc_mood = 0
        self._acc_hygiene = 0
        self._acc_energy = 0
        self._acc_poop = 0
        self._last_day_period = None  # "day" or "night"
        self._manual_sleep_override = False
        self._hibernation_done = False

    def add_log(self, text, time_label=""):
        prefix = ("[" + time_label + "] ") if time_label else ""
        self.logs.append(prefix + text)
        if len(self.logs) > 8:
            self.logs = self.logs[-8:]

    def next_evo_sec(self):
        if self.stage < len(STAGE_THRESHOLDS):
            return STAGE_THRESHOLDS[self.stage]
        return 0

    def _choose_adult_species(self):
        if self.night_awake_sec >= 14400 or (
            self.night_awake_sec >= 7200 and self.age_sec > 0 and self.night_awake_sec * 100 >= self.age_sec * 15
        ):
            return "night_ghost"
        if self.care_mistakes <= 2 and self.play_count >= self.feed_count:
            return "star_cat"
        if self.care_mistakes <= 4 and self.feed_count > self.play_count:
            return "chubby_dino"
        return "chill_slime"

    def _check_evolution(self, time_label=""):
        evolved = False
        while self.stage < 3 and self.age_sec >= STAGE_THRESHOLDS[self.stage]:
            self.stage += 1
            if self.stage == 1:
                self.species = "baby_blob"
                self.add_log("破壳啦！变成了" + SPECIES_CN[self.species], time_label)
            elif self.stage == 2:
                self.species = "teen_hopper"
                self.add_log("长大了！进化为" + SPECIES_CN[self.species], time_label)
            elif self.stage == 3:
                self.species = self._choose_adult_species()
                if self.species not in self.pokedex:
                    self.pokedex.append(self.species)
                self.add_log("成年进化！解锁" + SPECIES_CN[self.species], time_label)
            evolved = True
        return evolved

    def _check_sickness(self, dt_sec, time_label=""):
        if self.stage == 0:
            self.low_stat_sec = 0
            return False
        if self.hunger < 15 or self.hygiene < 15:
            self.low_stat_sec += dt_sec
        else:
            self.low_stat_sec = 0
        if not self.sick and (self.low_stat_sec >= 1800 or self.poop_count >= 3):
            self.sick = True
            self.care_mistakes += 1
            self.add_log("生病了，快给它治病吧", time_label)
            return True
        return False

    def sync_day_night(self, local_hour, time_label=""):
        if local_hour is None or self.stage == 0:
            return False
        period = "night" if is_night_hour(local_hour) else "day"
        if self._last_day_period is None:
            self._last_day_period = period
            if period == "night" and not self.sleeping:
                self.sleeping = True
                return True
            return False
        if period != self._last_day_period:
            self._last_day_period = period
            self._manual_sleep_override = False
            if period == "night" and not self.sleeping:
                self.sleeping = True
                self.add_log("夜深了，乖乖睡觉", time_label)
                return True
            if period == "day" and self.sleeping:
                self.sleeping = False
                self.add_log("天亮啦，元气醒来", time_label)
                return True
        return False

    def tick(self, dt_sec, local_hour=None, now_epoch=0, time_label=""):
        dt = int(dt_sec)
        if dt <= 0:
            return {"evolved": False, "sick_triggered": False, "dirty": False}

        dirty = False
        self.age_sec += dt
        if now_epoch > 0:
            self.last_epoch = int(now_epoch)

        if self.stage > 0:
            if not self.sleeping and is_night_hour(local_hour):
                self.night_awake_sec += dt

            h_period = 1440 if self.sleeping else 720
            self._acc_hunger += dt
            if self._acc_hunger >= h_period:
                drop = self._acc_hunger // h_period
                self._acc_hunger %= h_period
                new_h = _clamp(self.hunger - drop)
                if new_h != self.hunger:
                    self.hunger = new_h
                    dirty = True

            if not self.sleeping:
                m_period = 450 if self.poop_count > 0 else 900
                self._acc_mood += dt
                if self._acc_mood >= m_period:
                    drop = self._acc_mood // m_period
                    self._acc_mood %= m_period
                    new_m = _clamp(self.mood - drop)
                    if new_m != self.mood:
                        self.mood = new_m
                        dirty = True

            hy_period = 2400 if self.sleeping else 1200
            self._acc_hygiene += dt
            if self._acc_hygiene >= hy_period:
                drop = self._acc_hygiene // hy_period
                self._acc_hygiene %= hy_period
                new_hy = _clamp(self.hygiene - drop)
                if new_hy != self.hygiene:
                    self.hygiene = new_hy
                    dirty = True

            if self.sleeping:
                self._acc_energy += dt
                if self._acc_energy >= 360:
                    gain = self._acc_energy // 360
                    self._acc_energy %= 360
                    new_e = _clamp(self.energy + gain)
                    if new_e != self.energy:
                        self.energy = new_e
                        dirty = True
            else:
                self._acc_energy += dt
                if self._acc_energy >= 1080:
                    drop = self._acc_energy // 1080
                    self._acc_energy %= 1080
                    new_e = _clamp(self.energy - drop)
                    if new_e != self.energy:
                        self.energy = new_e
                        dirty = True

                self._acc_poop += dt
                if self._acc_poop >= 14400:
                    gain = self._acc_poop // 14400
                    self._acc_poop %= 14400
                    new_p = _clamp(self.poop_count + gain, 0, 3)
                    if new_p != self.poop_count:
                        self.poop_count = new_p
                        dirty = True

        sick_triggered = self._check_sickness(dt, time_label)
        evolved = self._check_evolution(time_label)
        if sick_triggered or evolved:
            dirty = True
        return {"evolved": evolved, "sick_triggered": sick_triggered, "dirty": dirty}

    def perform_action(self, action, now_epoch=0, time_label=""):
        if now_epoch > 0:
            self.last_epoch = int(now_epoch)

        if action == "feed":
            if self.stage == 0:
                self.age_sec += 60
                evolved = self._check_evolution(time_label)
                return {"ok": True, "effect": "heart", "msg": "轻轻摇了摇蛋", "evolved": evolved, "changed": True}
            if self.sleeping:
                return {"ok": False, "effect": "zzz", "msg": "正在睡觉呢", "evolved": False, "changed": False}
            self.hunger = _clamp(self.hunger + 25)
            self.energy = _clamp(self.energy + 3)
            self.feed_count += 1
            self.feeds_since_poop += 1
            if self.feeds_since_poop >= 3:
                self.feeds_since_poop = 0
                self.poop_count = _clamp(self.poop_count + 1, 0, 3)
            self.add_log("吃了一顿美食", time_label)
            return {"ok": True, "effect": "feed", "msg": "吃饱啦", "evolved": False, "changed": True}

        if action == "play":
            if self.stage == 0:
                self.age_sec += 60
                evolved = self._check_evolution(time_label)
                return {"ok": True, "effect": "heart", "msg": "蛋晃动了一下", "evolved": evolved, "changed": True}
            if self.sleeping:
                return {"ok": False, "effect": "zzz", "msg": "正在睡觉呢", "evolved": False, "changed": False}
            if self.sick:
                return {"ok": False, "effect": "sick", "msg": "生病了不想玩", "evolved": False, "changed": False}
            if self.energy < 10:
                return {"ok": False, "effect": "zzz", "msg": "太累了先睡一会", "evolved": False, "changed": False}
            self.mood = _clamp(self.mood + 25)
            self.energy = _clamp(self.energy - 8)
            self.hunger = _clamp(self.hunger - 4)
            self.play_count += 1
            self.add_log("开心玩耍了一会儿", time_label)
            return {"ok": True, "effect": "heart", "msg": "玩得好开心", "evolved": False, "changed": True}

        if action == "clean":
            self.poop_count = 0
            self.hygiene = _clamp(self.hygiene + 35)
            self.mood = _clamp(self.mood + 5)
            self.add_log("打扫得干干净净", time_label)
            return {"ok": True, "effect": "clean", "msg": "香喷喷啦", "evolved": False, "changed": True}

        if action == "heal":
            if self.sick:
                self.sick = False
                self.low_stat_sec = 0
                self.mood = _clamp(self.mood + 10)
                if self.hygiene < 30:
                    self.hygiene = 30
                self.add_log("吃药恢复健康啦", time_label)
                return {"ok": True, "effect": "heal", "msg": "病好啦", "evolved": False, "changed": True}
            return {"ok": True, "effect": "heart", "msg": "身体很健康", "evolved": False, "changed": False}

        if action == "sleep":
            if self.stage == 0:
                return {"ok": False, "effect": "heart", "msg": "蛋还没孵化哦", "evolved": False, "changed": False}
            self.sleeping = not self.sleeping
            self._manual_sleep_override = True
            msg = "关灯睡觉啦" if self.sleeping else "叫醒它啦"
            self.add_log(msg, time_label)
            return {
                "ok": True,
                "effect": "zzz" if self.sleeping else "heart",
                "msg": msg,
                "evolved": False,
                "changed": True,
            }

        return {"ok": False, "effect": "", "msg": "未知动作", "evolved": False, "changed": False}

    def apply_hibernation(self, now_epoch, time_label=""):
        now_ep = int(now_epoch)
        if self._hibernation_done or now_ep <= 0:
            return {"applied": False, "offline_sec": 0, "msg": ""}
        self._hibernation_done = True
        if self.last_epoch <= 0 or now_ep <= self.last_epoch:
            self.last_epoch = now_ep
            return {"applied": False, "offline_sec": 0, "msg": ""}

        offline_sec = now_ep - self.last_epoch
        self.last_epoch = now_ep
        if offline_sec < 600:
            return {"applied": False, "offline_sec": offline_sec, "msg": ""}

        if self.stage > 0:
            if self.hunger > 30:
                self.hunger = max(30, self.hunger - min(10, offline_sec // 7200))
            if self.mood > 25:
                self.mood = max(25, self.mood - min(15, offline_sec // 3600 + 3))
            self.energy = _clamp(self.energy + 20)
            self.add_log("冬眠醒来，好想你！", time_label)
        return {"applied": True, "offline_sec": offline_sec, "msg": "冬眠醒来，好想你！"}

    def rename(self, new_name):
        cleaned = str(new_name).strip()
        if not cleaned or len(cleaned) > 16:
            return False
        self.name = cleaned
        return True

    def new_egg(self, now_epoch=0, time_label=""):
        saved_dex = list(self.pokedex)
        saved_name = self.name
        self.__init__({"name": saved_name, "pokedex": saved_dex, "last_epoch": int(now_epoch)})
        self.add_log("获得了一颗新蛋！", time_label)

    def debug_boost(self, seconds, now_epoch=0, time_label=""):
        sec = int(seconds)
        if sec <= 0:
            return {"evolved": False}
        self.age_sec += sec
        if now_epoch > 0:
            self.last_epoch = int(now_epoch)
        evolved = self._check_evolution(time_label)
        return {"evolved": evolved}

    def to_dict(self):
        return {
            "name": self.name,
            "stage": self.stage,
            "species": self.species,
            "age_sec": self.age_sec,
            "hunger": self.hunger,
            "mood": self.mood,
            "hygiene": self.hygiene,
            "energy": self.energy,
            "poop_count": self.poop_count,
            "sick": self.sick,
            "sleeping": self.sleeping,
            "low_stat_sec": self.low_stat_sec,
            "feeds_since_poop": self.feeds_since_poop,
            "care_mistakes": self.care_mistakes,
            "feed_count": self.feed_count,
            "play_count": self.play_count,
            "night_awake_sec": self.night_awake_sec,
            "pokedex": list(self.pokedex),
            "last_epoch": self.last_epoch,
            "logs": list(self.logs),
        }

    @classmethod
    def from_dict(cls, data):
        return cls(data)

    def api_view(self, ip="", wifi_online=False, ntp_synced=False):
        view = self.to_dict()
        view["stage_cn"] = STAGE_NAMES.get(self.stage, "")
        view["species_cn"] = SPECIES_CN.get(self.species, self.species)
        view["species_en"] = SPECIES_EN.get(self.species, self.species.upper())
        view["next_evo_sec"] = self.next_evo_sec()
        view["pokedex_total"] = len(ADULT_SPECIES)
        view["ip"] = ip
        view["wifi_online"] = bool(wifi_online)
        view["ntp_synced"] = bool(ntp_synced)
        return view
```

- [ ] **Step 4: Run tests to verify all pass**

Run: `/opt/homebrew/bin/python3 -m unittest tests/test_pet_state.py -v`
Expected: `Ran 8 tests ... OK`

- [ ] **Step 5: Commit**

```bash
git add pet/__init__.py pet/pet_state.py tests/test_pet_state.py
git commit -m "feat(pet): add core pet state machine and evolution logic"
```

---

### Task 2: Double-File Atomic Persistence & Wi-Fi Config (`pet/storage.py`)

**Files:**
- Create: `pet/storage.py`
- Test: `tests/test_storage.py`

**Interfaces:**
- Consumes: `pet_state.PetState` (optional — `SaveStore` operates on `dict` payloads so it has zero circular dependencies).
- Produces:
  - `canonical_json(obj) -> str` (deterministic sorted-key JSON string, MicroPython-safe)
  - `crc32_bytes(raw_bytes) -> int` (unsigned 32-bit CRC32)
  - Class `SaveStore(base_dir="/")`:
    - `save(data_dict) -> bool` (writes `.tmp`, verifies readback + CRC32, rotates `.json` -> `.bak`, renames `.tmp` -> `.json`)
    - `load() -> tuple[dict | None, str]` (returns `(data_dict, source)` where `source` is `"primary" | "backup" | "tmp" | "none"`)
  - `load_wifi_config(base_dir="/") -> dict | None` (`{"SSID": str, "PASSWORD": str}` from `wifi.json` or legacy `wifi.txt`)
  - `save_wifi_config(ssid, password, base_dir="/") -> bool` (writes `wifi.json` atomically without touching `pet_save.*`)

- [ ] **Step 1: Write the failing tests in `tests/test_storage.py`**

```python
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pet"))
from storage import SaveStore, canonical_json, crc32_bytes, load_wifi_config, save_wifi_config  # noqa: E402


class TestStorage(unittest.TestCase):
    def test_canonical_json_is_key_order_independent(self):
        a = canonical_json({"b": 1, "a": [True, None, "你好"]})
        b = canonical_json({"a": [True, None, "你好"], "b": 1})
        self.assertEqual(a, b)
        self.assertEqual(crc32_bytes(a.encode("utf-8")), crc32_bytes(b.encode("utf-8")))

    def test_atomic_save_and_primary_load(self):
        with tempfile.TemporaryDirectory() as td:
            store = SaveStore(td)
            self.assertTrue(store.save({"name": "小团子", "hunger": 85}))
            data, src = store.load()
            self.assertEqual(src, "primary")
            self.assertEqual(data["name"], "小团子")
            self.assertEqual(data["hunger"], 85)

            # Second save rotates previous primary into .bak
            self.assertTrue(store.save({"name": "小团子", "hunger": 60}))
            self.assertTrue(os.path.exists(os.path.join(td, "pet_save.bak")))
            data2, src2 = store.load()
            self.assertEqual(src2, "primary")
            self.assertEqual(data2["hunger"], 60)

    def test_corrupt_primary_falls_back_to_backup(self):
        with tempfile.TemporaryDirectory() as td:
            store = SaveStore(td)
            store.save({"name": "小团子", "hunger": 88})
            store.save({"name": "小团子", "hunger": 72})
            # Simulate power cut corrupting primary file
            with open(os.path.join(td, "pet_save.json"), "wb") as f:
                f.write(b'{"schema_version":1,"data":{"name":"corrupt')
            data, src = store.load()
            self.assertEqual(src, "backup")
            self.assertEqual(data["hunger"], 88)

    def test_tampered_crc_falls_back_to_backup(self):
        with tempfile.TemporaryDirectory() as td:
            store = SaveStore(td)
            store.save({"name": "v1", "hunger": 50})
            store.save({"name": "v2", "hunger": 99})
            p_path = os.path.join(td, "pet_save.json")
            raw = json.loads(open(p_path, "r", encoding="utf-8").read())
            raw["data"]["hunger"] = 1
            open(p_path, "w", encoding="utf-8").write(json.dumps(raw))
            data, src = store.load()
            self.assertEqual(src, "backup")
            self.assertEqual(data["name"], "v1")

    def test_empty_directory_returns_none(self):
        with tempfile.TemporaryDirectory() as td:
            data, src = SaveStore(td).load()
            self.assertIsNone(data)
            self.assertEqual(src, "none")

    def test_wifi_config_reads_json_and_falls_back_to_legacy_wifi_txt(self):
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "wifi.txt"), "w", encoding="utf-8") as f:
                f.write('{"SSID":"MU","PASSWORD":"secret","CITY":"北京"}')
            cfg = load_wifi_config(td)
            self.assertEqual(cfg, {"SSID": "MU", "PASSWORD": "secret"})

            self.assertTrue(save_wifi_config("HomeNet", "pass123", td))
            cfg2 = load_wifi_config(td)
            self.assertEqual(cfg2, {"SSID": "HomeNet", "PASSWORD": "pass123"})


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `/opt/homebrew/bin/python3 -m unittest tests/test_storage.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'storage'`

- [ ] **Step 3: Write `pet/storage.py`**

```python
"""Crash-safe double-file LittleFS persistence and Wi-Fi config storage."""
import os

try:
    import ujson as json
except ImportError:
    import json

try:
    import ubinascii as _crc_mod
except ImportError:
    import zlib as _crc_mod

SCHEMA_VERSION = 1


def crc32_bytes(raw_bytes):
    return _crc_mod.crc32(raw_bytes) & 0xFFFFFFFF


def canonical_json(obj):
    """Deterministic sorted-key JSON serializer compatible with MicroPython ujson."""
    if isinstance(obj, dict):
        items = []
        for k in sorted(obj.keys()):
            items.append(json.dumps(str(k)) + ":" + canonical_json(obj[k]))
        return "{" + ",".join(items) + "}"
    if isinstance(obj, (list, tuple)):
        return "[" + ",".join(canonical_json(x) for x in obj) + "]"
    return json.dumps(obj)


def _join(base_dir, name):
    if base_dir == "/":
        return "/" + name
    if base_dir.endswith("/"):
        return base_dir + name
    return base_dir + "/" + name


def _safe_remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def _read_and_verify(path):
    if not _exists(path):
        return None
    try:
        with open(path, "r") as f:
            raw = f.read()
        obj = json.loads(raw)
        if not isinstance(obj, dict) or obj.get("schema_version") != SCHEMA_VERSION:
            return None
        data = obj.get("data")
        if not isinstance(data, dict):
            return None
        expected = int(obj.get("crc32", -1))
        actual = crc32_bytes(canonical_json(data).encode("utf-8"))
        if actual != expected:
            return None
        return data
    except Exception:
        return None


class SaveStore:
    def __init__(self, base_dir="/"):
        self.base_dir = base_dir
        self.primary = _join(base_dir, "pet_save.json")
        self.backup = _join(base_dir, "pet_save.bak")
        self.tmp = _join(base_dir, "pet_save.tmp")

    def save(self, data_dict):
        payload_str = canonical_json(data_dict)
        crc = crc32_bytes(payload_str.encode("utf-8"))
        envelope = '{"schema_version":%d,"data":%s,"crc32":%d}' % (SCHEMA_VERSION, payload_str, crc)
        try:
            with open(self.tmp, "w") as f:
                f.write(envelope)
            if _read_and_verify(self.tmp) is None:
                _safe_remove(self.tmp)
                return False
            if _exists(self.primary):
                _safe_remove(self.backup)
                os.rename(self.primary, self.backup)
            os.rename(self.tmp, self.primary)
            return True
        except Exception:
            _safe_remove(self.tmp)
            return False

    def load(self):
        for path, label in ((self.primary, "primary"), (self.backup, "backup"), (self.tmp, "tmp")):
            data = _read_and_verify(path)
            if data is not None:
                return data, label
        return None, "none"


def load_wifi_config(base_dir="/"):
    for fname in ("wifi.json", "wifi.txt"):
        path = _join(base_dir, fname)
        if not _exists(path):
            continue
        try:
            with open(path, "r") as f:
                obj = json.loads(f.read())
            ssid = str(obj.get("SSID", "")).strip()
            pwd = str(obj.get("PASSWORD", ""))
            if ssid:
                return {"SSID": ssid, "PASSWORD": pwd}
        except Exception:
            continue
    return None


def save_wifi_config(ssid, password, base_dir="/"):
    ssid = str(ssid).strip()
    if not ssid:
        return False
    tmp_path = _join(base_dir, "wifi.json.tmp")
    dst_path = _join(base_dir, "wifi.json")
    try:
        payload = canonical_json({"SSID": ssid, "PASSWORD": str(password)})
        with open(tmp_path, "w") as f:
            f.write(payload)
        _safe_remove(dst_path)
        os.rename(tmp_path, dst_path)
        return True
    except Exception:
        _safe_remove(tmp_path)
        return False
```

- [ ] **Step 4: Run tests to verify all pass**

Run: `/opt/homebrew/bin/python3 -m unittest tests/test_storage.py -v`
Expected: `Ran 6 tests ... OK`

- [ ] **Step 5: Commit**

```bash
git add pet/storage.py tests/test_storage.py
git commit -m "feat(pet): add crash-safe atomic LittleFS storage and Wi-Fi config"
```

---

### Task 3: Single-Button State Machine & Blue LED Controller (`pet/input_hal.py`)

**Files:**
- Create: `pet/input_hal.py`
- Test: `tests/test_input_hal.py`

**Interfaces:**
- Consumes: Optional `machine.Pin` on MicroPython.
- Produces:
  - Constants: `EVT_SHORT`, `EVT_DOUBLE`, `EVT_LONG`, `EVT_VERY_LONG`
  - Class `ButtonFSM(debounce_ms=30, double_ms=350, long_ms=1000, very_long_ms=6000)`:
    - `update(is_pressed: bool, now_ms: int) -> str | None`
  - Class `LedPatternFSM()`:
    - `trigger_event_flash(now_ms: int) -> None`
    - `update(now_ms: int, ap_setup: bool = False, alert: bool = False) -> bool` (returns desired LED on/off state)
  - Class `HardwareButton(pin_num=9)`: `is_pressed() -> bool`
  - Class `HardwareLed(pin_num=2)`: `set(on: bool) -> None`

- [ ] **Step 1: Write the failing tests in `tests/test_input_hal.py`**

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `/opt/homebrew/bin/python3 -m unittest tests/test_input_hal.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'input_hal'`

- [ ] **Step 3: Write `pet/input_hal.py`**

```python
"""Debounced single-button FSM and non-blocking LED pattern controller."""

EVT_SHORT = "SHORT_CLICK"
EVT_DOUBLE = "DOUBLE_CLICK"
EVT_LONG = "LONG_PRESS"
EVT_VERY_LONG = "VERY_LONG_PRESS"


class ButtonFSM:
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
        pressed = bool(is_pressed)
        if pressed != self._raw:
            self._raw = pressed
            self._raw_since = now_ms

        if pressed != self._stable and (now_ms - self._raw_since) >= self.debounce_ms:
            self._stable = pressed
            if pressed:
                self._press_start = now_ms
                self._suppress_release = False
            else:
                if self._suppress_release:
                    self._suppress_release = False
                    return None
                held = now_ms - self._press_start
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
            if (now_ms - self._press_start) >= self.very_long_ms:
                self._suppress_release = True
                self._pending_short = False
                return EVT_VERY_LONG

        if self._pending_short and not self._stable:
            if (now_ms - self._pending_since) >= self.double_ms:
                self._pending_short = False
                return EVT_SHORT

        return None


class LedPatternFSM:
    def __init__(self):
        self._flash_start = -1

    def trigger_event_flash(self, now_ms):
        self._flash_start = now_ms

    def update(self, now_ms, ap_setup=False, alert=False):
        if ap_setup:
            return ((now_ms // 200) % 2) == 0
        if self._flash_start >= 0:
            dt = now_ms - self._flash_start
            if dt < 480:
                return (dt < 120) or (240 <= dt < 360)
            self._flash_start = -1
        if alert:
            return (now_ms % 3000) < 150
        return False


class HardwareButton:
    def __init__(self, pin_num=9):
        from machine import Pin

        self._pin = Pin(pin_num, Pin.IN, Pin.PULL_UP)

    def is_pressed(self):
        return self._pin.value() == 0


class HardwareLed:
    def __init__(self, pin_num=2):
        from machine import Pin

        self._pin = Pin(pin_num, Pin.OUT)
        self._last = None

    def set(self, on):
        val = 1 if on else 0
        if val != self._last:
            self._pin.value(val)
            self._last = val
```

- [ ] **Step 4: Run tests to verify all pass**

Run: `/opt/homebrew/bin/python3 -m unittest tests/test_input_hal.py -v`
Expected: `Ran 5 tests ... OK`

- [ ] **Step 5: Commit**

```bash
git add pet/input_hal.py tests/test_input_hal.py
git commit -m "feat(pet): add single-button timing FSM and LED pattern controller"
```

---

### Task 4: 4-Bit Pixel Art Sprites & Contact-Sheet Preview (`pet/sprites.py`, `tools/preview_sprites.py`)

**Files:**
- Create: `pet/sprites.py`
- Create: `tools/preview_sprites.py`
- Test: `tests/test_sprites.py`

**Interfaces:**
- Consumes: `pet_state.ADULT_SPECIES` species names (`egg`, `baby_blob`, `teen_hopper`, `star_cat`, `chubby_dino`, `night_ghost`, `chill_slime`).
- Produces:
  - `rgb565_le(r, g, b) -> tuple[int, int]` (little-endian low/high bytes for `tftlcd.LCD15.write_buf`)
  - `PALETTE_RGB: dict[str, tuple[int, int, int]]` (hex keys `'1'..'f'`; `'0'` reserved for transparent)
  - `PALETTE_565: dict[str, tuple[int, int]]`
  - `PET_SPRITES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]]` (7 species × 2 animation frames, each `20` rows of `20` hex chars)
  - `ICONS: dict[str, tuple[str, ...]]` (keys: `feed`, `play`, `clean`, `heal`, `sleep`, `sun`, `moon`, `poop`, `heart`, `sick`, `zzz`, `wifi_on`, `wifi_off`, each `16` rows of `16` hex chars)

- [ ] **Step 1: Write the failing tests in `tests/test_sprites.py`**

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `/opt/homebrew/bin/python3 -m unittest tests/test_sprites.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'sprites'`

- [ ] **Step 3: Write `pet/sprites.py` and `tools/preview_sprites.py`**

Create `pet/sprites.py`:

```python
"""Compact 4-bit palette pixel-art sprites (20x20 pets, 16x16 icons)."""


def rgb565_le(r, g, b):
    v = ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)
    return (v & 0xFF, (v >> 8) & 0xFF)


# Hex keys '1'..'f' ('0' = transparent)
PALETTE_RGB = {
    "1": (26, 28, 44),     # deep ink outline
    "2": (244, 244, 244),  # bright white
    "3": (255, 214, 98),   # warm yellow / gold
    "4": (255, 148, 77),   # orange / dino belly
    "5": (242, 82, 110),   # rosy pink / heart / blush
    "6": (110, 214, 126),  # fresh green / dino / slime
    "7": (56, 152, 88),    # dark green shade
    "8": (94, 198, 248),   # sky cyan / blob / slime
    "9": (52, 128, 210),   # deep blue shade
    "a": (184, 134, 246),  # lavender / ghost
    "b": (122, 74, 186),   # purple shade
    "c": (166, 108, 62),   # warm brown / poop / meat
    "d": (112, 68, 38),    # dark brown
    "e": (255, 224, 178),  # cream / egg shell
    "f": (176, 186, 204),  # silver / gray
}

PALETTE_565 = {k: rgb565_le(v[0], v[1], v[2]) for k, v in PALETTE_RGB.items()}

# 20x20 pixel monsters (each has 2 animation frames)
PET_SPRITES = {
    "egg": (
        (
            "00000000000000000000",
            "00000000111100000000",
            "00000011eeee11000000",
            "000001eeeeeeee100000",
            "00001eee22eeeee10000",
            "00001ee222ee55e10000",
            "0001eee22ee555ee1000",
            "0001eeeeeeee55ee1000",
            "0001eeee33eeeeee1000",
            "0001eee333eeeeee1000",
            "0001eeee33eee88e1000",
            "0001eeeeeeee888e1000",
            "0001eee55eeee88e1000",
            "0001ee555eeeeeee1000",
            "00001ee55eeeeee10000",
            "00001eeeeeeeeee10000",
            "000001eeeeeeee100000",
            "00000011eeee11000000",
            "00000000111100000000",
            "00000000000000000000",
        ),
        (
            "00000000000000000000",
            "00000000011110000000",
            "000000011eeee1100000",
            "0000001eeeeeeee10000",
            "000001eee22eeeee1000",
            "000001ee222ee55e1000",
            "00001eee22ee555ee100",
            "00001eeeeeeee55ee100",
            "00001eeee33eeeeee100",
            "00001eee333eeeeee100",
            "00001eeee33eee88e100",
            "00001eeeeeeee888e100",
            "00001eee55eeee88e100",
            "00001ee555eeeeeee100",
            "000001ee55eeeeee1000",
            "000001eeeeeeeeee1000",
            "0000001eeeeeeee10000",
            "000000011eeee1100000",
            "00000000011110000000",
            "00000000000000000000",
        ),
    ),
    "baby_blob": (
        (
            "00000000000000000000",
            "00000000000000000000",
            "00000000000000000000",
            "00000000000000000000",
            "00000000111100000000",
            "00000011888811000000",
            "00000188228888100000",
            "00001882288888810000",
            "00018888888888881000",
            "00018888888888881000",
            "00188811888811888100",
            "00188811888811888100",
            "00185588888888558100",
            "00188888811888888100",
            "00188888888888889100",
            "00019888888888891000",
            "00001999999999910000",
            "00000111111111100000",
            "00000000000000000000",
            "00000000000000000000",
        ),
        (
            "00000000000000000000",
            "00000000000000000000",
            "00000000111100000000",
            "00000011888811000000",
            "00000188228888100000",
            "00001882288888810000",
            "00018888888888881000",
            "00018888888888881000",
            "00018811888811881000",
            "00018811888811881000",
            "00015588888888551000",
            "00018888811888881000",
            "00018888855888881000",
            "00001988888888910000",
            "00000199999999100000",
            "00000011111111000000",
            "00000000000000000000",
            "00000000000000000000",
            "00000000000000000000",
            "00000000000000000000",
        ),
    ),
    "teen_hopper": (
        (
            "00000000000000000000",
            "00001100000000110000",
            "00016610000001661000",
            "00016561111116561000",
            "00001666666666610000",
            "00016662266666661000",
            "00166662666666666100",
            "00166666666666666100",
            "00166116666661166100",
            "00166116666661166100",
            "00165566611666556100",
            "00166666666666666100",
            "00016666eeee66661000",
            "0001666eeeeee6661000",
            "0001766eeeeee6671000",
            "00001776666667710000",
            "00001771000017710000",
            "00017771000017771000",
            "00011110000001111000",
            "00000000000000000000",
        ),
        (
            "00001100000000110000",
            "00016610000001661000",
            "00016561111116561000",
            "00001666666666610000",
            "00016662266666661000",
            "00166662666666666100",
            "00166666666666666100",
            "00166116666661166100",
            "00166116666661166100",
            "00165566611666556100",
            "00166666655666666100",
            "00016666eeee66661000",
            "0001666eeeeee6661000",
            "0001766eeeeee6671000",
            "00001776666667710000",
            "00017710000001771000",
            "00011100000000111000",
            "00000000000000000000",
            "00000000000000000000",
            "00000000000000000000",
        ),
    ),
    "star_cat": (
        (
            "00000000033000000000",
            "00011000333300011000",
            "00133100033000133100",
            "00135311111111353100",
            "00135333333333353100",
            "00133333223333333100",
            "00133333333333333100",
            "00133113333331133100",
            "00133123333331233100",
            "01335533355333553310",
            "00133333133133333100",
            "00013333222233331000",
            "00014332222223341000",
            "00014332233223341110",
            "00014432222223441331",
            "00001443333334410131",
            "00001441000014410010",
            "00001221000012210000",
            "00001111000011110000",
            "00000000000000000000",
        ),
        (
            "00000000333300000000",
            "00011000033000011000",
            "00133111111111133100",
            "00135333333333353100",
            "00133333223333333100",
            "00133333333333333100",
            "00133113333331133100",
            "00133123333331233100",
            "01335533355333553310",
            "00133333155133333100",
            "00013333222233331000",
            "00014332222223341010",
            "00014332233223341331",
            "00014432222223441110",
            "00001443333334410000",
            "00012210000001221000",
            "00011100000000111000",
            "00000000000000000000",
            "00000000000000000000",
            "00000000000000000000",
        ),
    ),
    "chubby_dino": (
        (
            "00000000440000000000",
            "00000011111110000000",
            "00000166666661000000",
            "00004166226666100000",
            "00001666666666610000",
            "00041666116666610000",
            "00001666126666610000",
            "00001666666665510000",
            "00041666666661110000",
            "00001666664441000000",
            "00016666644444100000",
            "00166666444444410000",
            "01667666443344410000",
            "01777666444444410000",
            "00111766644444610000",
            "00000176666666710000",
            "00000177100017710000",
            "00000122100012210000",
            "00000111100011110000",
            "00000000000000000000",
        ),
        (
            "00000000440000000000",
            "00000011111110000000",
            "00000166666661000000",
            "00004166226666100000",
            "00001666666666610000",
            "00041666116666610000",
            "00001666126666610000",
            "00001666666665510000",
            "00041666666661510000",
            "00001666664441100000",
            "00116666644444100000",
            "01666666444444410000",
            "01777666443344410000",
            "00117666444444410000",
            "00001766644444610000",
            "00000176666666710000",
            "00001771000001771000",
            "00001221000001221000",
            "00001111000001111000",
            "00000000000000000000",
        ),
    ),
    "night_ghost": (
        (
            "00000000000000000000",
            "00000001111110000000",
            "0000011aaaaaa1100000",
            "00001aa22aaaaaa10000",
            "0001aa22aaaaaaaa1000",
            "0001aaaaaaaaaaaa1000",
            "001aaaaaaaaaaaaaa100",
            "001aaaa33aaaa33aa100",
            "001aaaa33aaaa33aa100",
            "001aa55aaaaaa55aa100",
            "001aaaaaaa11aaaaa100",
            "001aaaaaa1551aaaa100",
            "001aaaaaaaaaaaaaa100",
            "001abaaaaaaaaaaba100",
            "001abbaaaaaaaabba100",
            "001bbbaaabbbaaabb100",
            "00011101111110111000",
            "00000000000000000000",
            "00000000000000000000",
            "00000000000000000000",
        ),
        (
            "00000001111110000000",
            "0000011aaaaaa1100000",
            "00001aa22aaaaaa10000",
            "0001aa22aaaaaaaa1000",
            "0001aaaaaaaaaaaa1000",
            "001aaaaaaaaaaaaaa100",
            "001aaaa33aaaa33aa100",
            "001aaaa33aaaa33aa100",
            "001aa55aaaaaa55aa100",
            "001aaaaaaa11aaaaa100",
            "001aaaaaaaaaaaaaa100",
            "001abaaaaaaaaaaba100",
            "001abbaaaaaaaabba100",
            "0001bbbaaabbbaabb100",
            "00001110111110111000",
            "00000000000000000000",
            "00000000000000000000",
            "00000000000000000000",
            "00000000000000000000",
            "00000000000000000000",
        ),
    ),
    "chill_slime": (
        (
            "00000000000000000000",
            "00000000000000000000",
            "00000000011000000000",
            "00000000166100000000",
            "00000001888810000000",
            "00000118888881100000",
            "00001882288888810000",
            "00018822288888881000",
            "00188822888888888100",
            "00188888888888888100",
            "01888111888811188810",
            "01888888888888888810",
            "01855888811888855810",
            "01888888888888888810",
            "01988888888888888910",
            "01998888888888889910",
            "00199999999999999100",
            "00011111111111111000",
            "00000000000000000000",
            "00000000000000000000",
        ),
        (
            "00000000000000000000",
            "00000000000000000000",
            "00000000000000000000",
            "00000000011000000000",
            "00000000166100000000",
            "00000011888811000000",
            "00001188228888110000",
            "00018882288888881000",
            "00188888888888888100",
            "01888888888888888810",
            "01888111888811188810",
            "01855888888888855810",
            "01888888811888888810",
            "01988888888888888910",
            "01998888888888889910",
            "01999999999999999910",
            "00111111111111111100",
            "00000000000000000000",
            "00000000000000000000",
            "00000000000000000000",
        ),
    ),
}

# 16x16 UI & status icons
ICONS = {
    "feed": (
        "0000000000000000",
        "0000001111100000",
        "000001cccc410000",
        "00001cc2ccc41000",
        "00001ccccccc1000",
        "00001ccccccd1000",
        "000001ccccd10000",
        "0000001ccd100000",
        "0000012211000000",
        "0000122100000000",
        "0011221000000000",
        "0122210000000000",
        "0122121000000000",
        "0011011000000000",
        "0000000000000000",
        "0000000000000000",
    ),
    "play": (
        "0000000000000000",
        "0000000110000000",
        "0000001331000000",
        "0000001331000000",
        "0000013333100000",
        "0111113333111110",
        "0133333223333310",
        "0013333223333100",
        "0001333333331000",
        "0000133333310000",
        "0001333333331000",
        "0001333113331000",
        "0013331001333100",
        "0013310000133100",
        "0011100000011100",
        "0000000000000000",
    ),
    "clean": (
        "0000000000000000",
        "0000000000011000",
        "00000000001cc100",
        "0000000001cc1000",
        "000000001cc10000",
        "00000001cc100000",
        "0000001cc1000000",
        "0000011110000000",
        "0000188881000000",
        "0001882888100000",
        "0018888888810000",
        "0188833888881000",
        "0188388388881000",
        "0011111111110000",
        "0000000000000000",
        "0000000000000000",
    ),
    "heal": (
        "0000000000000000",
        "0000011111100000",
        "0000015555100000",
        "0000015555100000",
        "0000015555100000",
        "0111115555111110",
        "0155555225555510",
        "0155555225555510",
        "0155555555555510",
        "0155555555555510",
        "0111115555111110",
        "0000015555100000",
        "0000015555100000",
        "0000015555100000",
        "0000011111100000",
        "0000000000000000",
    ),
    "sleep": (
        "0000000000000000",
        "0000001111000000",
        "0000113331000000",
        "0001333310000000",
        "0013333100000000",
        "0013331000003000",
        "0133331000033300",
        "0133331000003000",
        "0133331000000000",
        "0013331000000000",
        "0013333100001000",
        "0001333311133100",
        "0000133333331000",
        "0000011333110000",
        "0000000111000000",
        "0000000000000000",
    ),
    "sun": (
        "0000000330000000",
        "0000000330000000",
        "0030000000000300",
        "0003003333003000",
        "0000033333300000",
        "0000333223330000",
        "0003333223333000",
        "3303333333333033",
        "3303333333333033",
        "0003333333333000",
        "0000333333330000",
        "0000033333300000",
        "0003003333003000",
        "0030000000000300",
        "0000000330000000",
        "0000000330000000",
    ),
    "moon": (
        "0000000000000000",
        "0000003333000000",
        "0000333330000000",
        "0003333000000000",
        "0033330000002000",
        "0033300000022200",
        "0333300000002000",
        "0333300000000000",
        "0333300000000000",
        "0033300000000000",
        "0033330000000000",
        "0003333000033000",
        "0000333333330000",
        "0000003333000000",
        "0000000000000000",
        "0000000000000000",
    ),
    "poop": (
        "0000000000000000",
        "0000000110000000",
        "0000001cc1000000",
        "000001cccc100000",
        "00001cc2ccc10000",
        "0001cccccccc1000",
        "00011cccccc11000",
        "001cccccccccc100",
        "001cc2ccccccd100",
        "01ccccccccccc100",
        "011ccccccccc1100",
        "1ccccccccccccd10",
        "1c2ccccccccccd10",
        "1dddddddddddd100",
        "0111111111111000",
        "0000000000000000",
    ),
    "heart": (
        "0000000000000000",
        "0001110000111000",
        "0015551001555100",
        "0155255115555510",
        "0152255555555510",
        "0155555555555510",
        "0155555555555510",
        "0015555555555100",
        "0001555555551000",
        "0000155555510000",
        "0000015555100000",
        "0000001551000000",
        "0000000110000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
    ),
    "sick": (
        "0000000000000000",
        "0000111111110000",
        "0001aaaaaaaa1000",
        "001aaaaaaaaaa100",
        "001aa11aa11aa100",
        "001aa11aa11aa100",
        "001aaaaaaaaaa100",
        "001aaaa11aaaa100",
        "0001aaaaaaaa1000",
        "00001aa11aa10000",
        "0000111111110000",
        "0000000000000000",
        "0015500000055100",
        "0000155115510000",
        "0015500000055100",
        "0000000000000000",
    ),
    "zzz": (
        "0000000000000000",
        "0000000088888800",
        "0000000000008800",
        "0000000000088000",
        "0000000000880000",
        "0000000008800000",
        "0000000088888800",
        "0000000000000000",
        "0022222000000000",
        "0000022000000000",
        "0000220000000000",
        "0002200000000000",
        "0022222000000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
    ),
    "wifi_on": (
        "0000000000000000",
        "0000000000000000",
        "0000666666660000",
        "0066666666666600",
        "0660000000000660",
        "0000066666600000",
        "0006666666666000",
        "0006000000006000",
        "0000006666000000",
        "0000066666600000",
        "0000000000000000",
        "0000000660000000",
        "0000000660000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
    ),
    "wifi_off": (
        "0000000000000000",
        "0050000000000000",
        "0005ffffffff0000",
        "00ff5fffffff0000",
        "0ff0050000000ff0",
        "00000f5ffff00000",
        "000ffff5fffff000",
        "000f00005000f000",
        "000000fff5000000",
        "00000fffff500000",
        "0000000000050000",
        "0000000ff0005000",
        "0000000ff0000500",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
    ),
}
```

Create `tools/preview_sprites.py`:

```python
"""Render a PNG contact sheet of all pyPet sprites and icons using stdlib only."""
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pet"))
from sprites import ICONS, PALETTE_RGB, PET_SPRITES  # noqa: E402


def write_png(path, width, height, rgb_bytes):
    def chunk(tag, data):
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    raw = bytearray()
    stride = width * 3
    for y in range(height):
        raw.append(0)
        raw.extend(rgb_bytes[y * stride : (y + 1) * stride])
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b"")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)


def blit(canvas, cw, x0, y0, grid, scale, bg):
    for r, row in enumerate(grid):
        for c, ch in enumerate(row):
            col = bg if ch == "0" else PALETTE_RGB[ch]
            for dy in range(scale):
                yy = y0 + r * scale + dy
                for dx in range(scale):
                    xx = x0 + c * scale + dx
                    idx = (yy * cw + xx) * 3
                    canvas[idx : idx + 3] = bytes(col)


def main():
    out_path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/pypet_sprites_preview.png"
    cw, ch = 720, 320
    bg = (135, 206, 250)
    canvas = bytearray(bytes(bg) * (cw * ch))

    for i, sp in enumerate(PET_SPRITES):
        frames = PET_SPRITES[sp]
        x = 16 + i * 100
        blit(canvas, cw, x, 16, frames[0], 4, bg)
        blit(canvas, cw, x, 112, frames[1], 4, (18, 24, 58))

    for i, name in enumerate(ICONS):
        x = 16 + i * 52
        blit(canvas, cw, x, 224, ICONS[name], 3, (36, 40, 56))

    write_png(out_path, cw, ch, canvas)
    print("Wrote preview:", out_path)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run sprite tests and verify preview renders**

Run: `/opt/homebrew/bin/python3 -m unittest tests/test_sprites.py -v`
Expected: `Ran 3 tests ... OK`

- [ ] **Step 5: Commit**

```bash
git add pet/sprites.py tools/preview_sprites.py tests/test_sprites.py
git commit -m "feat(pet): add 4-bit pixel sprites, UI icons, and preview generator"
```

---

### Task 5: Fixed-Buffer RGB565 Partial Renderer (`pet/renderer.py`)

**Files:**
- Create: `pet/renderer.py`
- Test: `tests/test_renderer.py`

**Interfaces:**
- Consumes: `pet/sprites.py` (`ICONS`, `PALETTE_565`, `PET_SPRITES`, `rgb565_le`), `pet/pet_state.py` (`ACTIONS`, `ADULT_SPECIES`, `SPECIES_EN`, `PetState`).
- Produces:
  - Class `Renderer(lcd)`:
    - Allocates one `self._buf = bytearray(80 * 80 * 2)` reused for all `write_buf` blits.
    - `invalidate() -> None` (forces next draw to repaint full screen)
    - `render_main(pet, cursor_idx, anim_frame, effect_icon, is_night, wifi_online, time_str) -> None`
    - `render_detail(pet, ip, wifi_online) -> None`
    - `render_ap_setup(ssid, ip) -> None`

- [ ] **Step 1: Write the failing tests in `tests/test_renderer.py`**

```python
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pet"))
from pet_state import PetState  # noqa: E402
from renderer import Renderer  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `/opt/homebrew/bin/python3 -m unittest tests/test_renderer.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'renderer'`

- [ ] **Step 3: Write `pet/renderer.py`**

```python
"""Fixed-buffer RGB565 partial renderer for 240x240 tftlcd.LCD15."""
from pet_state import ACTIONS, ADULT_SPECIES, SPECIES_EN
from sprites import ICONS, PALETTE_565, PET_SPRITES, rgb565_le

BLACK = (0, 0, 0)
WHITE = (245, 245, 245)
BAR_BG = (28, 32, 46)
CARD_BG = (20, 24, 38)
DAY_SKY = (135, 206, 250)
DAY_GRASS = (92, 184, 92)
NIGHT_SKY = (18, 24, 58)
NIGHT_GRASS = (32, 74, 62)
GOLD = (255, 214, 98)
GREEN = (98, 214, 120)
ORANGE = (255, 152, 74)
RED = (242, 82, 110)
CYAN = (94, 198, 248)
GRAY = (96, 106, 124)

POOP_SLOTS = ((16, 136), (192, 136), (156, 136))


class Renderer:
    def __init__(self, lcd):
        self.d = lcd
        self._buf = bytearray(80 * 80 * 2)
        self._mv = memoryview(self._buf)
        self.invalidate()

    def invalidate(self):
        self._mode = None
        self._k_top = None
        self._k_bg = None
        self._k_pet = None
        self._k_effect = None
        self._k_poop = None
        self._k_cursor = None
        self._k_detail = None

    def _blit_grid(self, grid, x, y, scale, bg_rgb):
        h_cells = len(grid)
        w_cells = len(grid[0])
        w_px = w_cells * scale
        h_px = h_cells * scale
        bg_lo, bg_hi = rgb565_le(bg_rgb[0], bg_rgb[1], bg_rgb[2])
        buf = self._buf
        idx = 0
        for row in grid:
            row_start = idx
            for ch in row:
                if ch == "0":
                    lo, hi = bg_lo, bg_hi
                else:
                    lo, hi = PALETTE_565[ch]
                for _ in range(scale):
                    buf[idx] = lo
                    buf[idx + 1] = hi
                    idx += 2
            row_bytes_len = w_px * 2
            for _ in range(scale - 1):
                buf[idx : idx + row_bytes_len] = buf[row_start : row_start + row_bytes_len]
                idx += row_bytes_len
        self.d.write_buf(self._mv[: w_px * h_px * 2], x, y, w_px, h_px)

    def _draw_mini_bar(self, x, y, w, h, val, color):
        self.d.drawRect(x, y, w, h, WHITE, border=1, fillcolor=BLACK)
        inner_w = max(0, int((w - 2) * val / 100))
        if inner_w > 0:
            self.d.drawRect(x + 1, y + 1, inner_w, h - 2, color, border=1, fillcolor=color)

    def _draw_top_bar(self, pet, wifi_online, time_str):
        key = (wifi_online, time_str, pet.hunger // 4, pet.mood // 4)
        if key == self._k_top:
            return
        self._k_top = key
        self.d.drawRect(0, 0, 240, 32, BAR_BG, border=1, fillcolor=BAR_BG)
        self._blit_grid(ICONS["wifi_on" if wifi_online else "wifi_off"], 6, 8, 1, BAR_BG)
        self.d.printStr(time_str[:6], 28, 8, WHITE, size=2)
        self._draw_mini_bar(116, 6, 54, 8, pet.hunger, ORANGE if pet.hunger >= 25 else RED)
        self._draw_mini_bar(116, 18, 54, 8, pet.mood, GREEN if pet.mood >= 25 else RED)
        self._draw_mini_bar(178, 6, 54, 8, pet.hygiene, CYAN if pet.hygiene >= 25 else RED)
        self._draw_mini_bar(178, 18, 54, 8, pet.energy, GOLD if pet.energy >= 25 else RED)

    def _draw_stage_bg(self, is_night):
        if self._k_bg == is_night:
            return
        self._k_bg = is_night
        sky = NIGHT_SKY if is_night else DAY_SKY
        grass = NIGHT_GRASS if is_night else DAY_GRASS
        self.d.drawRect(0, 32, 240, 136, sky, border=1, fillcolor=sky)
        self.d.drawRect(0, 168, 240, 28, grass, border=1, fillcolor=grass)
        self._blit_grid(ICONS["moon" if is_night else "sun"], 12, 42, 2, sky)
        if is_night:
            for sx, sy in ((64, 48), (112, 42), (186, 50), (212, 74)):
                self.d.drawRect(sx, sy, 3, 3, GOLD, border=1, fillcolor=GOLD)
        # Background changed: force foreground redraw
        self._k_pet = None
        self._k_effect = None
        self._k_poop = None

    def _draw_pet(self, pet, anim_frame, is_night):
        frame_idx = 0 if pet.sleeping else (anim_frame & 1)
        bounce_y = 84 if (pet.sleeping or frame_idx == 0) else 80
        key = (pet.species, frame_idx, bounce_y, is_night)
        if key == self._k_pet:
            return
        self._k_pet = key
        sky = NIGHT_SKY if is_night else DAY_SKY
        # Clear 4px vertical bounce strip above & below sprite cleanly
        self.d.drawRect(80, 78, 80, 6, sky, border=1, fillcolor=sky)
        self.d.drawRect(80, 160, 80, 8, sky, border=1, fillcolor=sky)
        frames = PET_SPRITES.get(pet.species, PET_SPRITES["egg"])
        self._blit_grid(frames[frame_idx], 80, bounce_y, 4, sky)

    def _draw_status_bubble(self, pet, effect_icon, is_night):
        icon = effect_icon
        if not icon:
            if pet.sick:
                icon = "sick"
            elif pet.sleeping:
                icon = "zzz"
            elif pet.hunger < 25:
                icon = "feed"
        key = (icon, is_night)
        if key == self._k_effect:
            return
        self._k_effect = key
        sky = NIGHT_SKY if is_night else DAY_SKY
        if icon and icon in ICONS:
            self._blit_grid(ICONS[icon], 172, 60, 2, sky)
        else:
            self.d.drawRect(172, 60, 32, 32, sky, border=1, fillcolor=sky)

    def _draw_poops(self, pet, is_night):
        key = (pet.poop_count, is_night)
        if key == self._k_poop:
            return
        self._k_poop = key
        sky = NIGHT_SKY if is_night else DAY_SKY
        for i, (px, py) in enumerate(POOP_SLOTS):
            if i < pet.poop_count:
                self._blit_grid(ICONS["poop"], px, py, 2, sky)
            else:
                self.d.drawRect(px, py, 32, 32, sky, border=1, fillcolor=sky)

    def _draw_action_bar(self, cursor_idx):
        if self._k_cursor == cursor_idx:
            return
        prev = self._k_cursor
        self._k_cursor = cursor_idx
        indices = range(len(ACTIONS)) if prev is None else (prev, cursor_idx)
        for i in indices:
            x = i * 48
            sel = i == cursor_idx
            border_col = GOLD if sel else BAR_BG
            bg_col = (52, 58, 82) if sel else BAR_BG
            self.d.drawRect(x, 196, 48, 44, bg_col, border=1, fillcolor=bg_col)
            if sel:
                self.d.drawRect(x + 1, 197, 46, 42, border_col, border=2)
            self._blit_grid(ICONS[ACTIONS[i]], x + 8, 202, 2, bg_col)

    def render_main(self, pet, cursor_idx, anim_frame, effect_icon, is_night, wifi_online, time_str):
        if self._mode != "main":
            self.invalidate()
            self._mode = "main"
        self._draw_top_bar(pet, wifi_online, time_str)
        self._draw_stage_bg(is_night)
        self._draw_pet(pet, anim_frame, is_night)
        self._draw_status_bubble(pet, effect_icon, is_night)
        self._draw_poops(pet, is_night)
        self._draw_action_bar(cursor_idx)

    def render_detail(self, pet, ip, wifi_online):
        key = (
            pet.species,
            pet.stage,
            pet.age_sec // 60,
            pet.hunger,
            pet.mood,
            pet.hygiene,
            pet.energy,
            len(pet.pokedex),
            ip,
            wifi_online,
            pet.sick,
        )
        if self._mode == "detail" and self._k_detail == key:
            return
        if self._mode != "detail":
            self.invalidate()
            self._mode = "detail"
            self.d.fill(CARD_BG)
        self._k_detail = key

        self.d.drawRect(0, 0, 240, 240, CARD_BG, border=1, fillcolor=CARD_BG)
        sp_label = "STG%d %s" % (pet.stage, SPECIES_EN.get(pet.species, pet.species.upper()))
        self.d.printStr(sp_label, 10, 10, GOLD, size=2)

        hrs = pet.age_sec // 3600
        mins = (pet.age_sec % 3600) // 60
        days = hrs // 24
        self.d.printStr("AGE %dd %02dh %02dm" % (days, hrs % 24, mins), 10, 36, WHITE, size=2)

        rows = (
            ("HGR", pet.hunger, ORANGE),
            ("MOD", pet.mood, GREEN),
            ("HYG", pet.hygiene, CYAN),
            ("ENG", pet.energy, GOLD),
        )
        for idx, (lbl, val, col) in enumerate(rows):
            y = 66 + idx * 24
            self.d.printStr(lbl, 10, y, WHITE, size=2)
            self._draw_mini_bar(60, y + 3, 126, 12, val, col if val >= 20 else RED)
            self.d.printStr("%3d" % val, 192, y, WHITE, size=2)

        nxt = pet.next_evo_sec()
        pct = 100 if nxt == 0 else min(100, int(pet.age_sec * 100 / nxt))
        self.d.printStr("EVO", 10, 166, WHITE, size=2)
        self._draw_mini_bar(60, 169, 126, 12, pct, (184, 134, 246))
        self.d.printStr("%3d%%" % pct, 190, 166, WHITE, size=2)

        self.d.printStr("DEX %d/%d" % (len(pet.pokedex), len(ADULT_SPECIES)), 10, 192, CYAN, size=2)
        net_txt = ip if (wifi_online and ip) else "OFFLINE"
        self.d.printStr(net_txt[:18], 10, 216, GREEN if wifi_online else GRAY, size=2)

    def render_ap_setup(self, ssid, ip):
        if self._mode == "ap_setup":
            return
        self.invalidate()
        self._mode = "ap_setup"
        self.d.fill(CARD_BG)
        self.d.printStr("WIFI SETUP", 36, 20, GOLD, size=3)
        self.d.printStr("1.Connect AP:", 12, 74, WHITE, size=2)
        self.d.printStr(ssid[:18], 12, 100, CYAN, size=2)
        self.d.printStr("2.Open Browser:", 12, 136, WHITE, size=2)
        self.d.printStr("http://" + ip, 12, 162, GREEN, size=2)
        self.d.printStr("Hold 1s to Exit", 12, 206, GRAY, size=2)
```

- [ ] **Step 4: Run tests to verify all pass**

Run: `/opt/homebrew/bin/python3 -m unittest tests/test_renderer.py -v`
Expected: `Ran 2 tests ... OK`

- [ ] **Step 5: Commit**

```bash
git add pet/renderer.py tests/test_renderer.py
git commit -m "feat(pet): add fixed-buffer RGB565 partial renderer"
```

---

### Task 6: HTTP Web Router, Mobile Chinese UI & Non-Blocking Wi-Fi Manager (`pet/net_web.py`)

**Files:**
- Create: `pet/net_web.py`
- Test: `tests/test_web_router.py`

**Interfaces:**
- Consumes: `pet/pet_state.py` (`ACTIONS`, `PetState`), `pet/storage.py` (`load_wifi_config`, `save_wifi_config`).
- Produces:
  - `parse_http_request(raw_bytes) -> tuple[str, str, dict, bytes]` (`method, path, query_dict, body_bytes`)
  - Class `WebRouter(pet, on_mutation=None, get_net_info=None, on_save_wifi=None)`:
    - `handle_lan(method, path, query, body, now_epoch=0, time_label="") -> tuple[int, str, list[bytes]]`
    - `handle_ap(method, path, query, body) -> tuple[int, str, list[bytes], bool]` (4th item `wifi_saved`)
  - Class `NetManager(pet, router, base_dir="/")`:
    - Properties: `wifi_online: bool`, `ip: str`, `ntp_synced: bool`, `ap_active: bool`
    - `start_background() -> None`
    - `enter_ap_setup(now_ms: int) -> None`
    - `exit_ap_setup() -> None`
    - `poll(now_ms: int) -> dict` (returns `{"ntp_just_synced": bool, "wifi_changed": bool, "ap_exited": bool}`)
    - `local_time_info() -> tuple[int | None, str, int]` (`local_hour, HH:MM str, unix_epoch`)

- [ ] **Step 1: Write the failing tests in `tests/test_web_router.py`**

```python
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pet"))
from net_web import WebRouter, parse_http_request  # noqa: E402
from pet_state import PetState  # noqa: E402


class TestWebRouter(unittest.TestCase):
    def setUp(self):
        self.pet = PetState({"stage": 1, "species": "baby_blob", "hunger": 50, "mood": 50})
        self.mutations = []
        self.saved_wifi = []
        self.router = WebRouter(
            self.pet,
            on_mutation=lambda eff, immediate: self.mutations.append((eff, immediate)),
            get_net_info=lambda: ("192.168.3.24", True, True),
            on_save_wifi=lambda s, p: self.saved_wifi.append((s, p)) or True,
        )

    def test_parse_http_request_query_and_body(self):
        raw = b"POST /api/action?type=feed HTTP/1.1\r\nHost: 192.168.3.24\r\nContent-Length: 2\r\n\r\n{}"
        method, path, q, body = parse_http_request(raw)
        self.assertEqual(method, "POST")
        self.assertEqual(path, "/api/action")
        self.assertEqual(q, {"type": "feed"})
        self.assertEqual(body, b"{}")

    def test_get_dashboard_streams_in_small_chunks(self):
        code, ctype, chunks = self.router.handle_lan("GET", "/", {}, b"")
        self.assertEqual(code, 200)
        self.assertIn("text/html", ctype)
        self.assertTrue(all(len(c) <= 1024 for c in chunks))
        html = b"".join(chunks).decode("utf-8")
        self.assertIn("pyPet", html)
        self.assertNotIn("http://cdn", html)

    def test_get_state_and_post_action_query_and_json(self):
        code, _, chunks = self.router.handle_lan("GET", "/api/state", {}, b"")
        self.assertEqual(code, 200)
        st = json.loads(b"".join(chunks).decode("utf-8"))
        self.assertEqual(st["species"], "baby_blob")
        self.assertEqual(st["ip"], "192.168.3.24")

        code2, _, chunks2 = self.router.handle_lan("POST", "/api/action", {"type": "feed"}, b"")
        self.assertEqual(code2, 200)
        self.assertEqual(self.pet.hunger, 75)
        self.assertTrue(len(self.mutations) == 1)

        code3, _, _ = self.router.handle_lan("POST", "/api/action", {}, b'{"action":"play"}')
        self.assertEqual(code3, 200)
        self.assertEqual(self.pet.mood, 75)

        code_bad, _, _ = self.router.handle_lan("POST", "/api/action", {"type": "invalid"}, b"")
        self.assertEqual(code_bad, 400)

    def test_rename_new_egg_and_debug_boost(self):
        code, _, _ = self.router.handle_lan("POST", "/api/rename", {}, '{"name":"波奇"}'.encode("utf-8"))
        self.assertEqual(code, 200)
        self.assertEqual(self.pet.name, "波奇")

        code_b, _, _ = self.router.handle_lan("POST", "/api/debug_boost", {}, b'{"seconds":200000}')
        self.assertEqual(code_b, 200)
        self.assertEqual(self.pet.stage, 3)

        code_no, _, _ = self.router.handle_lan("POST", "/api/new_egg", {}, b'{"confirm":false}')
        self.assertEqual(code_no, 400)

        code_yes, _, _ = self.router.handle_lan("POST", "/api/new_egg", {}, b'{"confirm":true}')
        self.assertEqual(code_yes, 200)
        self.assertEqual(self.pet.stage, 0)
        self.assertEqual(len(self.pet.pokedex), 1)

    def test_ap_setup_saves_wifi_only(self):
        code, _, chunks, saved = self.router.handle_ap("GET", "/", {}, b"")
        self.assertEqual(code, 200)
        self.assertFalse(saved)
        self.assertIn("pyPet", b"".join(chunks).decode("utf-8"))

        code2, _, _, saved2 = self.router.handle_ap("POST", "/save_wifi", {}, b"ssid=My+WiFi&password=p%40ss")
        self.assertEqual(code2, 200)
        self.assertTrue(saved2)
        self.assertEqual(self.saved_wifi, [("My WiFi", "p@ss")])


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `/opt/homebrew/bin/python3 -m unittest tests/test_web_router.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'net_web'`

- [ ] **Step 3: Write `pet/net_web.py`**

```python
"""Non-blocking Wi-Fi, NTP (UTC+8), HTTP router, and on-demand AP setup."""
import gc
import time

try:
    import ujson as json
except ImportError:
    import json

from pet_state import ACTIONS
from storage import load_wifi_config, save_wifi_config

EPOCH_OFFSET = 946684800 if time.gmtime(0)[0] == 2000 else 0
AP_SSID = "pyPet-Setup"
AP_IP = "192.168.4.1"
AP_TIMEOUT_MS = 180000

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>pyPet 电子宠物</title>
<style>
body{margin:0;background:#141826;color:#f4f4f4;font-family:-apple-system,sans-serif;padding:14px}
.card{max-width:440px;margin:0 auto 12px;background:#1f2438;border-radius:14px;padding:14px;box-shadow:0 4px 16px rgba(0,0,0,.35)}
h1{margin:0 0 6px;font-size:20px;color:#ffd662;display:flex;justify-content:space-between;align-items:center}
.tag{font-size:12px;background:#2f3754;padding:3px 8px;border-radius:99px;color:#5ec6f8}
.bar{background:#101320;border-radius:8px;height:12px;overflow:hidden;margin:4px 0 8px}
.fill{height:100%;transition:width .3s}
.grid{display:grid;grid-template-columns:repeat(5,1fr);gap:6px;margin-top:8px}
button{border:0;border-radius:10px;padding:10px 4px;background:#2f3754;color:#fff;font-size:13px;cursor:pointer}
button:active{transform:scale(.96);background:#42507a}
.row{display:flex;gap:8px;margin-top:8px}
input{flex:1;background:#101320;border:1px solid #3c4668;color:#fff;border-radius:8px;padding:8px}
.logs{font-size:12px;color:#b8c2d8;line-height:1.6;margin:6px 0 0;padding-left:16px}
.msg{font-size:13px;color:#6ed67e;min-height:18px;margin-top:6px}
details{margin-top:8px;font-size:12px;color:#9aa6c0}
</style></head><body>
<div class="card">
<h1><span id="nm">pyPet</span><span class="tag" id="sp">--</span></h1>
<div style="font-size:13px;color:#b8c2d8" id="meta">加载中...</div>
<div style="margin-top:10px;font-size:12px">饱食 <span id="vh">0</span>
<div class="bar"><div id="bh" class="fill" style="background:#ff944d"></div></div>
心情 <span id="vm">0</span>
<div class="bar"><div id="bm" class="fill" style="background:#6ed67e"></div></div>
清洁 <span id="vy">0</span>
<div class="bar"><div id="by" class="fill" style="background:#5ec6f8"></div></div>
精力 <span id="ve">0</span>
<div class="bar"><div id="be" class="fill" style="background:#ffd662"></div></div></div>
<div class="grid">
<button onclick="act('feed')">喂食</button>
<button onclick="act('play')">玩耍</button>
<button onclick="act('clean')">清洁</button>
<button onclick="act('heal')">治病</button>
<button onclick="act('sleep')">睡觉</button>
</div><div class="msg" id="msg"></div></div>
<div class="card">
<div style="font-size:14px;color:#ffd662">图鉴与改名 <span id="dex" class="tag">0/4</span></div>
<div class="row"><input id="ni" maxlength="16" placeholder="输入宠物名字"><button style="padding:8px 14px" onclick="ren()">改名</button></div>
<details><summary>更多操作（重孵新蛋 / 体验加速）</summary>
<div class="row"><button style="flex:1;background:#5a2e42" onclick="reegg()">保留图鉴重孵新蛋</button>
<button style="flex:1;background:#2b4f60" onclick="boost(600)">+10分钟</button>
<button style="flex:1;background:#2b4f60" onclick="boost(28800)">+8小时</button></div>
</details></div>
<div class="card"><div style="font-size:14px;color:#ffd662">最近记录</div><ul class="logs" id="logs"></ul></div>
<script>
const $=id=>document.getElementById(id);
function render(s){
$('nm').textContent=s.name;$('sp').textContent=s.stage_cn+' · '+s.species_cn;
const h=Math.floor(s.age_sec/3600),m=Math.floor((s.age_sec%3600)/60);
$('meta').textContent='陪伴 '+h+'小时'+m+'分 | 便便:'+s.poop_count+(s.sick?' | 生病中':'')+(s.sleeping?' | 睡眠中':'');
[['h',s.hunger],['m',s.mood],['y',s.hygiene],['e',s.energy]].forEach(([k,v])=>{$('v'+k).textContent=v;$('b'+k).style.width=v+'%';});
$('dex').textContent=(s.pokedex||[]).length+'/'+s.pokedex_total;
$('logs').innerHTML=(s.logs||[]).slice().reverse().map(x=>'<li>'+x.replace(/</g,'&lt;')+'</li>').join('');
}
async function sync(){try{const r=await fetch('/api/state');render(await r.json());}catch(e){}}
async function act(a){const r=await fetch('/api/action?type='+a,{method:'POST'});const j=await r.json();$('msg').textContent=j.msg||'';if(j.state)render(j.state);}
async function ren(){const v=$('ni').value.trim();if(!v)return;const r=await fetch('/api/rename',{method:'POST',body:JSON.stringify({name:v})});const j=await r.json();$('msg').textContent=j.msg||'';if(j.state)render(j.state);}
async function reegg(){if(!confirm('确认保留图鉴并重新孵蛋？'))return;const r=await fetch('/api/new_egg',{method:'POST',body:JSON.stringify({confirm:true})});const j=await r.json();$('msg').textContent=j.msg||'';if(j.state)render(j.state);}
async function boost(sec){const r=await fetch('/api/debug_boost',{method:'POST',body:JSON.stringify({seconds:sec})});const j=await r.json();$('msg').textContent=j.msg||'';if(j.state)render(j.state);}
sync();setInterval(sync,5000);
</script></body></html>"""

AP_HTML = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>pyPet Wi-Fi 配网</title>
<style>body{background:#141826;color:#fff;font-family:sans-serif;padding:20px}
.box{max-width:360px;margin:20px auto;background:#1f2438;padding:18px;border-radius:12px}
input,button{width:100%;box-sizing:border-box;padding:10px;margin:8px 0;border-radius:8px;border:0}
input{background:#101320;color:#fff;border:1px solid #3c4668}
button{background:#ffd662;color:#141826;font-weight:700}</style></head>
<body><div class="box"><h2>pyPet Wi-Fi 配网</h2>
<p style="font-size:13px;color:#b8c2d8">仅配置 2.4G Wi-Fi，不会清除宠物存档。</p>
<form method="POST" action="/save_wifi">
<input name="ssid" placeholder="Wi-Fi 名称 (SSID)" required>
<input name="password" type="password" placeholder="Wi-Fi 密码">
<button type="submit">保存并返回宠物</button></form></div></body></html>"""


def _unquote(s):
    s = s.replace("+", " ")
    out = bytearray()
    i = 0
    n = len(s)
    while i < n:
        if s[i] == "%" and i + 2 < n:
            try:
                out.append(int(s[i + 1 : i + 3], 16))
                i += 3
                continue
            except ValueError:
                pass
        out.extend(s[i].encode("utf-8"))
        i += 1
    return out.decode("utf-8", "replace")


def _parse_qs(qs):
    res = {}
    if not qs:
        return res
    for pair in qs.split("&"):
        if "=" in pair:
            k, v = pair.split("=", 1)
            res[_unquote(k)] = _unquote(v)
        elif pair:
            res[_unquote(pair)] = ""
    return res


def parse_http_request(raw_bytes):
    sep = raw_bytes.find(b"\r\n\r\n")
    if sep < 0:
        head, body = raw_bytes, b""
    else:
        head, body = raw_bytes[:sep], raw_bytes[sep + 4 :]
    lines = head.decode("utf-8", "replace").split("\r\n")
    if not lines or " " not in lines[0]:
        return "", "", {}, body
    parts = lines[0].split(" ")
    method = parts[0].upper()
    target = parts[1] if len(parts) > 1 else "/"
    if "?" in target:
        path, qs = target.split("?", 1)
    else:
        path, qs = target, ""
    return method, path, _parse_qs(qs), body


def _chunk_bytes(data, size=1024):
    return [data[i : i + size] for i in range(0, len(data), size)]


def _json_resp(code, obj):
    return code, "application/json; charset=utf-8", _chunk_bytes(json.dumps(obj).encode("utf-8"))


class WebRouter:
    def __init__(self, pet, on_mutation=None, get_net_info=None, on_save_wifi=None):
        self.pet = pet
        self.on_mutation = on_mutation
        self.get_net_info = get_net_info or (lambda: ("", False, False))
        self.on_save_wifi = on_save_wifi

    def _state(self):
        ip, online, ntp = self.get_net_info()
        return self.pet.api_view(ip=ip, wifi_online=online, ntp_synced=ntp)

    def _notify(self, effect, immediate):
        if self.on_mutation:
            self.on_mutation(effect, immediate)

    def _parse_json_body(self, body):
        if not body:
            return {}
        try:
            obj = json.loads(body.decode("utf-8"))
            return obj if isinstance(obj, dict) else {}
        except Exception:
            return {}

    def handle_lan(self, method, path, query, body, now_epoch=0, time_label=""):
        if method == "GET" and path == "/":
            return 200, "text/html; charset=utf-8", _chunk_bytes(DASHBOARD_HTML.encode("utf-8"))

        if method == "GET" and path == "/api/state":
            return _json_resp(200, self._state())

        if method == "POST" and path == "/api/action":
            data = self._parse_json_body(body)
            action = query.get("type") or data.get("action", "")
            if action not in ACTIONS:
                return _json_resp(400, {"ok": False, "msg": "不支持的动作"})
            res = self.pet.perform_action(action, now_epoch=now_epoch, time_label=time_label)
            if res["changed"] or res["effect"]:
                self._notify(res["effect"], res["evolved"])
            return _json_resp(200, {"ok": res["ok"], "msg": res["msg"], "state": self._state()})

        if method == "POST" and path == "/api/rename":
            data = self._parse_json_body(body)
            if not self.pet.rename(data.get("name", "")):
                return _json_resp(400, {"ok": False, "msg": "名称需 1~16 字"})
            self._notify("heart", True)
            return _json_resp(200, {"ok": True, "msg": "改名成功", "state": self._state()})

        if method == "POST" and path == "/api/new_egg":
            data = self._parse_json_body(body)
            if data.get("confirm") is not True:
                return _json_resp(400, {"ok": False, "msg": "需要确认参数"})
            self.pet.new_egg(now_epoch=now_epoch, time_label=time_label)
            self._notify("heart", True)
            return _json_resp(200, {"ok": True, "msg": "已重新孵蛋", "state": self._state()})

        if method == "POST" and path == "/api/debug_boost":
            data = self._parse_json_body(body)
            sec = int(data.get("seconds", 0))
            if sec <= 0 or sec > 300000:
                return _json_resp(400, {"ok": False, "msg": "时长参数非法"})
            res = self.pet.debug_boost(sec, now_epoch=now_epoch, time_label=time_label)
            self._notify("heart", True)
            msg = "触发进化啦！" if res["evolved"] else "已加速成长"
            return _json_resp(200, {"ok": True, "msg": msg, "state": self._state()})

        return _json_resp(404, {"ok": False, "msg": "Not Found"})

    def handle_ap(self, method, path, query, body):
        if method == "POST" and path == "/save_wifi":
            form = _parse_qs(body.decode("utf-8", "replace"))
            ssid = form.get("ssid", "").strip()
            pwd = form.get("password", "")
            if not ssid:
                return 400, "text/plain; charset=utf-8", [b"Missing SSID"], False
            ok = True if self.on_save_wifi is None else bool(self.on_save_wifi(ssid, pwd))
            if ok:
                msg = "<html><meta charset='utf-8'><body><h3>已保存 Wi-Fi，设备正在返回宠物界面...</h3></body></html>"
                return 200, "text/html; charset=utf-8", _chunk_bytes(msg.encode("utf-8")), True
            return 500, "text/plain; charset=utf-8", [b"Save failed"], False
        return 200, "text/html; charset=utf-8", _chunk_bytes(AP_HTML.encode("utf-8")), False


class NetManager:
    """MicroPython non-blocking Wi-Fi STA/AP, NTP UTC+8, and HTTP server."""

    def __init__(self, pet, router, base_dir="/"):
        self.pet = pet
        self.router = router
        self.base_dir = base_dir
        self.wifi_online = False
        self.ip = ""
        self.ntp_synced = False
        self.ap_active = False

        self._state = "IDLE"
        self._state_ms = 0
        self._ap_start_ms = 0
        self._wlan = None
        self._ap = None
        self._srv = None
        self._poller = None

    def _close_server(self):
        if self._poller and self._srv:
            try:
                self._poller.unregister(self._srv)
            except Exception:
                pass
        if self._srv:
            try:
                self._srv.close()
            except Exception:
                pass
        self._srv = None
        self._poller = None

    def _start_http(self):
        import select
        import usocket as socket

        self._close_server()
        srv = socket.socket()
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("0.0.0.0", 80))
        srv.listen(2)
        srv.setblocking(False)
        poller = select.poll()
        poller.register(srv, select.POLLIN)
        self._srv = srv
        self._poller = poller

    def start_background(self, now_ms=0):
        cfg = load_wifi_config(self.base_dir)
        if not cfg:
            self._state = "OFFLINE"
            self._state_ms = now_ms
            return
        try:
            import network

            if self._wlan is None:
                self._wlan = network.WLAN(network.STA_IF)
            self._wlan.active(True)
            if not self._wlan.isconnected():
                self._wlan.connect(cfg["SSID"], cfg["PASSWORD"])
            self._state = "CONNECTING"
            self._state_ms = now_ms
        except Exception:
            self._state = "OFFLINE"
            self._state_ms = now_ms

    def enter_ap_setup(self, now_ms):
        try:
            import network

            self._close_server()
            if self._wlan:
                try:
                    self._wlan.active(False)
                except Exception:
                    pass
            self.wifi_online = False
            self._ap = network.WLAN(network.AP_IF)
            self._ap.active(True)
            self._ap.config(essid=AP_SSID, authmode=0)
            self._start_http()
            self.ap_active = True
            self._ap_start_ms = now_ms
            self._state = "AP_SETUP"
        except Exception:
            self.ap_active = False

    def exit_ap_setup(self, now_ms=0):
        self._close_server()
        if self._ap:
            try:
                self._ap.active(False)
            except Exception:
                pass
        self.ap_active = False
        self._state = "IDLE"
        self.start_background(now_ms)

    def _sync_ntp(self):
        try:
            import ntptime

            ntptime.NTP_DELTA = 3155644800  # UTC+8 Beijing time
            for host in ("ntp1.aliyun.com", "pool.ntp.org"):
                try:
                    ntptime.host = host
                    ntptime.settime()
                    self.ntp_synced = True
                    return True
                except Exception:
                    continue
        except Exception:
            pass
        return False

    def local_time_info(self):
        if not self.ntp_synced:
            return None, "DAY%d" % (self.pet.age_sec // 86400 + 1), 0
        lt = time.localtime()
        hhmm = "%02d:%02d" % (lt[3], lt[4])
        return lt[3], hhmm, int(time.time()) + EPOCH_OFFSET

    def _serve_one_http(self, now_ms):
        if not self._poller or not self._srv:
            return False
        events = self._poller.poll(0)
        if not events:
            return False
        conn = None
        wifi_saved = False
        try:
            conn, _ = self._srv.accept()
            conn.settimeout(1.5)
            raw = b""
            while b"\r\n\r\n" not in raw and len(raw) < 2048:
                chunk = conn.recv(512)
                if not chunk:
                    break
                raw += chunk
            if not raw:
                return False
            sep = raw.find(b"\r\n\r\n")
            if sep >= 0:
                clen = 0
                for line in raw[:sep].decode("utf-8", "replace").split("\r\n")[1:]:
                    if line.lower().startswith("content-length:"):
                        try:
                            clen = min(2048, int(line.split(":", 1)[1].strip()))
                        except ValueError:
                            clen = 0
                        break
                while len(raw) - (sep + 4) < clen:
                    chunk = conn.recv(512)
                    if not chunk:
                        break
                    raw += chunk
            method, path, query, body = parse_http_request(raw)
            if self.ap_active:
                code, ctype, chunks, wifi_saved = self.router.handle_ap(method, path, query, body)
            else:
                _, hhmm, epoch = self.local_time_info()
                code, ctype, chunks = self.router.handle_lan(method, path, query, body, epoch, hhmm)
            status_txt = {200: "OK", 400: "Bad Request", 404: "Not Found", 500: "Error"}.get(code, "OK")
            total_len = sum(len(c) for c in chunks)
            hdr = "HTTP/1.0 %d %s\r\nContent-Type: %s\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % (
                code,
                status_txt,
                ctype,
                total_len,
            )
            conn.sendall(hdr.encode("utf-8"))
            for c in chunks:
                conn.sendall(c)
        except Exception:
            pass
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass
            gc.collect()
        if wifi_saved:
            self.exit_ap_setup(now_ms)
            return True
        return False

    def poll(self, now_ms):
        res = {"ntp_just_synced": False, "wifi_changed": False, "ap_exited": False}
        if self.ap_active:
            if (now_ms - self._ap_start_ms) >= AP_TIMEOUT_MS:
                self.exit_ap_setup(now_ms)
                res["ap_exited"] = True
                return res
            if self._serve_one_http(now_ms):
                res["ap_exited"] = True
            return res

        if self._state == "CONNECTING":
            if self._wlan and self._wlan.isconnected():
                self.wifi_online = True
                self.ip = self._wlan.ifconfig()[0]
                res["wifi_changed"] = True
                if not self.ntp_synced and self._sync_ntp():
                    res["ntp_just_synced"] = True
                try:
                    self._start_http()
                except Exception:
                    pass
                self._state = "ONLINE"
                self._state_ms = now_ms
            elif (now_ms - self._state_ms) >= 15000:
                if self._wlan:
                    try:
                        self._wlan.active(False)
                    except Exception:
                        pass
                self.wifi_online = False
                self._state = "OFFLINE"
                self._state_ms = now_ms

        elif self._state == "ONLINE":
            if not (self._wlan and self._wlan.isconnected()):
                self._close_server()
                self.wifi_online = False
                self.ip = ""
                res["wifi_changed"] = True
                self._state = "OFFLINE"
                self._state_ms = now_ms
            else:
                self._serve_one_http(now_ms)

        elif self._state == "OFFLINE":
            if (now_ms - self._state_ms) >= 600000:
                self.start_background(now_ms)

        return res
```

- [ ] **Step 4: Run tests to verify all pass**

Run: `/opt/homebrew/bin/python3 -m unittest tests/test_web_router.py -v`
Expected: `Ran 5 tests ... OK`

- [ ] **Step 5: Commit**

```bash
git add pet/net_web.py tests/test_web_router.py
git commit -m "feat(pet): add non-blocking Wi-Fi/NTP manager and Chinese LAN web UI"
```

---

### Task 7: Main Loop Coordinator & Entry Point (`pet/boot.py`, `pet/main.py`)

**Files:**
- Create: `pet/boot.py`
- Create: `pet/main.py`
- Test: `tests/test_main_loop.py`

**Interfaces:**
- Consumes: `pet_state.PetState`, `storage.SaveStore`, `input_hal.ButtonFSM`, `input_hal.LedPatternFSM`, `renderer.Renderer`, `net_web.WebRouter`, `net_web.NetManager`.
- Produces:
  - Class `PetApp(lcd, store, btn_hal, led_hal, net_mgr=None, base_dir="/")`:
    - `step(now_ms: int) -> None` (executes one 50ms tick: input, 1Hz pet tick, throttled save, LED, animation, render, network poll)
    - `on_web_mutation(effect: str, immediate: bool, now_ms: int) -> None`
  - `run() -> None` (hardware entry point with 2s delayed `WDT(timeout=60000)` and `gc.mem_free()` safeguard).

- [ ] **Step 1: Write the failing tests in `tests/test_main_loop.py`**

```python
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

    def printStr(self, text, x, y, color, size=1):
        pass

    def write_buf(self, buf, x, y, w, h):
        self.buf_calls += 1


class FakeBtn:
    def __init__(self):
        self.pressed = False

    def is_pressed(self):
        return self.pressed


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


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `/opt/homebrew/bin/python3 -m unittest tests/test_main_loop.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'main'`

- [ ] **Step 3: Write `pet/boot.py` and `pet/main.py`**

Create `pet/boot.py`:

```python
# Minimal boot.py for pyPet (keeps serial REPL clean and fast)
```

Create `pet/main.py`:

```python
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

        evt = self.btn_fsm.update(self.btn_hal.is_pressed(), now_ms)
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


def run():
    import tftlcd
    from machine import WDT

    lcd = tftlcd.LCD15(portrait=1)
    store = SaveStore("/")
    app = PetApp(lcd, store, HardwareButton(9), HardwareLed(2), base_dir="/")
    print("pyPet boot ok; save=" + app.load_source + " species=" + app.pet.species)

    wdt = None
    start_ms = _ticks_ms()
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
        time.sleep(0.05)


if __name__ == "__main__":
    run()
```

- [ ] **Step 4: Run entire unit test suite**

Run: `/opt/homebrew/bin/python3 -m unittest discover -s tests -v`
Expected: All tests across all 6 test files PASS with 0 errors.

- [ ] **Step 5: Commit**

```bash
git add pet/boot.py pet/main.py tests/test_main_loop.py
git commit -m "feat(pet): add PetApp main loop coordinator and hardware entry point"
```

---

### Task 8: Raw-Paste Flow-Controlled Deployer & Live Hardware Verification (`tools/deploy_pet.py`)

**Files:**
- Create: `tools/deploy_pet.py`

**Interfaces:**
- Consumes: `pet/*.py` files, serial port `/dev/cu.usbmodem1101` via `pyserial`.
- Produces: CLI `tools/deploy_pet.py [--port /dev/cu.usbmodem1101] [--clean-legacy] [--write-wifi SSID PASSWORD] [--reset]` that:
  1. Interrupts running script (or watchdog-resets if USB-JTAG stalled) and enters MicroPython Raw-Paste REPL (`\x05A\x01`, 64-byte chunking, automatic fallback).
  2. Optionally removes old weather-clock directories/files (`/data`, `/libs`, `/ui`, `/README.md`) while **strictly preserving** `/pet_save.*` and `/wifi.*`.
  3. Uploads all `pet/*.py` (skipping `__init__.py`, uploading `main.py` last).
  4. Verifies exact size and `ubinascii.crc32` for every uploaded file.
  5. Resets board into normal flash boot (`SPI_FAST_FLASH_BOOT`) and prints 4 seconds of boot log.

- [ ] **Step 1: Write `tools/deploy_pet.py`**

```python
"""Deploy pet/ MicroPython application to 01Studio pyClock with Raw-Paste flow control and CRC32 check."""
import argparse
import base64
import json
import os
import sys
import time
import zlib
import serial

REPO_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PET_DIR = os.path.join(REPO_DIR, "pet")
DEFAULT_PORT = "/dev/cu.usbmodem1101"


class RawPasteBoard:
    def __init__(self, port=DEFAULT_PORT, baud=115200):
        self.port = port
        self.baud = baud
        self.s = None
        self.raw = False
        self._rx = bytearray()

    def _fill(self):
        w = self.s.in_waiting
        d = self.s.read(w if w > 0 else 1)
        if d:
            self._rx.extend(d)
            return True
        return False

    def _clear(self):
        self._rx.clear()
        self.s.reset_input_buffer()

    def _read_exact(self, n, timeout=10.0):
        t0 = time.time()
        while len(self._rx) < n:
            if time.time() - t0 > timeout:
                raise TimeoutError(f"Timeout reading {n} bytes (got {bytes(self._rx)!r})")
            if not self._fill():
                time.sleep(0.001)
        out = bytes(self._rx[:n])
        del self._rx[:n]
        return out

    def _read_until(self, suffix, timeout=20.0):
        t0 = time.time()
        while True:
            idx = self._rx.find(suffix)
            if idx >= 0:
                end = idx + len(suffix)
                out = bytes(self._rx[:end])
                del self._rx[:end]
                return out
            if time.time() - t0 > timeout:
                raise TimeoutError(f"Timeout waiting for {suffix!r} (got {bytes(self._rx)!r})")
            if not self._fill():
                time.sleep(0.001)

    def connect(self):
        self.s = serial.Serial(self.port, self.baud, timeout=0.05, write_timeout=2)
        # Safe DTR/RTS order: release DTR before RTS so USB-JTAG stays out of download mode
        self.s.dtr = False
        self.s.rts = False
        time.sleep(0.25)
        self.s.dtr = True
        t0 = time.time()
        buf = b""
        while time.time() - t0 < 8.0:
            self.s.write(b"\x03")
            d = self.s.read(4096)
            if d:
                buf += d
                if b">>>" in buf[-300:]:
                    break
            time.sleep(0.05)
        if b">>>" not in buf[-300:]:
            # Hardware reset via RTS with DTR=False, interrupt during boot
            self.s.dtr = False
            time.sleep(0.05)
            self.s.rts = True
            time.sleep(0.12)
            self.s.rts = False
            time.sleep(0.05)
            self.s.dtr = True
            t0 = time.time()
            buf = b""
            while time.time() - t0 < 10.0:
                self.s.write(b"\x03")
                d = self.s.read(4096)
                if d:
                    buf += d
                    if b">>>" in buf[-300:]:
                        break
                time.sleep(0.04)
            if b">>>" not in buf[-300:]:
                raise RuntimeError(f"Could not reach MicroPython prompt: {buf[-200:]!r}")
        self._clear()
        self.s.write(b"\x01")
        banner = self._read_until(b"raw REPL; CTRL-B to exit\r\n>", timeout=3.0)
        if b"raw REPL" not in banner:
            raise RuntimeError(f"Failed to enter raw REPL: {banner!r}")
        self.raw = True

    def ex_ok(self, code, timeout=30.0):
        code_bytes = code.encode("utf-8") if isinstance(code, str) else code
        self._clear()
        self.s.write(b"\x05A\x01")
        resp = self._read_exact(2, timeout=3.0)
        if resp == b"R\x01":
            hdr = self._read_exact(2, timeout=3.0)
            win = hdr[0] | (hdr[1] << 8)
            rem = win
            i = 0
            while i < len(code_bytes):
                while rem == 0 or len(self._rx) > 0 or self.s.in_waiting > 0:
                    ctrl = self._read_exact(1, timeout=10.0)
                    if ctrl == b"\x01":
                        rem += win
                    elif ctrl == b"\x04":
                        self.s.write(b"\x04")
                        raise RuntimeError(f"Raw paste aborted at byte {i}")
                    else:
                        raise RuntimeError(f"Unexpected raw paste control byte: {ctrl!r}")
                piece = code_bytes[i : i + rem]
                for j in range(0, len(piece), 64):
                    self.s.write(piece[j : j + 64])
                rem -= len(piece)
                i += len(piece)
            self.s.write(b"\x04")
            self._read_until(b"\x04", timeout=10.0)
        else:
            self._read_until(b">", timeout=3.0)
            for j in range(0, len(code_bytes), 64):
                self.s.write(code_bytes[j : j + 64])
                time.sleep(0.008)
            self.s.write(b"\x04")
            if self._read_exact(2, timeout=5.0) != b"OK":
                raise RuntimeError("Fallback raw REPL failed")

        out = self._read_until(b"\x04", timeout=timeout)[:-1]
        err = self._read_until(b"\x04>", timeout=timeout)[:-2]
        if err.strip():
            raise RuntimeError(f"Device error: {err.decode('utf-8', 'replace')[:400]}")
        return out

    def write_file(self, remote_path, data, chunk=2048):
        self.ex_ok(f"import ubinascii\n__f=open({remote_path!r},'wb')")
        for i in range(0, len(data), chunk):
            b64 = base64.b64encode(data[i : i + chunk]).decode()
            self.ex_ok(f"__f.write(ubinascii.a2b_base64(b'{b64}'))")
        self.ex_ok("__f.close()\ndel __f")

    def crc32(self, remote_path):
        out = self.ex_ok(
            f"import ubinascii\n__f=open({remote_path!r},'rb')\n__c=0\n"
            "while True:\n    __b=__f.read(2048)\n    if not __b: break\n    __c=ubinascii.crc32(__b,__c)\n"
            "__f.close()\ndel __f\nprint('CRC', __c)\n",
            timeout=60.0,
        ).decode("utf-8", "replace")
        for line in out.splitlines():
            if line.startswith("CRC "):
                return int(line.split()[1]) & 0xFFFFFFFF
        raise RuntimeError(f"Missing CRC output: {out!r}")

    def clean_legacy_weather_files(self):
        code = (
            "import os\n"
            "def rmrf(p):\n"
            "    try:\n"
            "        st=os.stat(p)\n"
            "    except OSError:\n"
            "        return\n"
            "    if st[0]&0x4000:\n"
            "        for n in os.listdir(p): rmrf(p+'/'+n)\n"
            "        os.rmdir(p)\n"
            "    else:\n"
            "        os.remove(p)\n"
            "for target in ('/data', '/libs', '/ui', '/README.md'):\n"
            "    rmrf(target)\n"
            "print('CLEANED')\n"
        )
        self.ex_ok(code, timeout=30.0)

    def reset_and_tail(self, seconds=4.0):
        self.s.write(b"\x02")
        time.sleep(0.1)
        self.s.dtr = False
        self.s.rts = False
        time.sleep(0.05)
        self.s.rts = True
        time.sleep(0.15)
        self.s.rts = False
        time.sleep(0.05)
        self.s.dtr = True
        buf = b""
        t0 = time.time()
        while time.time() - t0 < seconds:
            d = self.s.read(4096)
            if d:
                buf += d
            time.sleep(0.05)
        return buf.decode("utf-8", "replace")

    def close(self):
        try:
            if self.s:
                if self.raw:
                    self.s.write(b"\x02")
                self.s.close()
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser(description="Deploy pyPet to pyClock")
    ap.add_argument("--port", default=DEFAULT_PORT)
    ap.add_argument("--clean-legacy", action="store_true", help="Remove legacy weather-clock files (/data,/libs,/ui,/README.md)")
    ap.add_argument("--write-wifi", nargs=2, metavar=("SSID", "PASSWORD"), help="Write /wifi.json on board")
    ap.add_argument("--no-reset", action="store_true")
    args = ap.parse_args()

    files = []
    for fn in sorted(os.listdir(PET_DIR)):
        if fn.endswith(".py") and fn != "__init__.py":
            files.append((os.path.join(PET_DIR, fn), "/" + fn))
    files.sort(key=lambda item: (item[1] == "/main.py", item[1]))

    b = RawPasteBoard(args.port)
    b.connect()
    try:
        if args.clean_legacy:
            b.clean_legacy_weather_files()
            print("Cleaned legacy weather assets")

        if args.write_wifi:
            ssid, pwd = args.write_wifi
            payload = json.dumps({"SSID": ssid, "PASSWORD": pwd}).encode("utf-8")
            b.write_file("/wifi.json", payload)
            print("Wrote /wifi.json for SSID:", ssid)

        for idx, (lp, rp) in enumerate(files, 1):
            data = open(lp, "rb").read()
            t0 = time.time()
            b.write_file(rp, data)
            lcrc = zlib.crc32(data) & 0xFFFFFFFF
            bcrc = b.crc32(rp)
            if bcrc != lcrc:
                raise RuntimeError(f"CRC mismatch on {rp}: board={hex(bcrc)} local={hex(lcrc)}")
            print(f"[{idx}/{len(files)}] OK {rp} ({len(data)} B, crc={hex(bcrc)}, {time.time()-t0:.2f}s)")

        out = b.ex_ok("import os\nsv=os.statvfs('/')\nprint('LS:', os.listdir('/'))\nprint('VFS_FREE:', sv[0]*sv[3], '/', sv[0]*sv[2])").decode()
        print(out.strip())

        if not args.no_reset:
            log = b.reset_and_tail(4.5)
            print("--- BOOT LOG ---")
            print(log)
    finally:
        b.close()


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Generate sprite preview PNG and visually inspect it**

Run: `/opt/homebrew/bin/python3 tools/preview_sprites.py /Users/zhaoyi/.gemini/antigravity/brain/b398ef77-26ec-4fb6-97a1-cf3d01a04ca9/scratch/pypet_sprites.png`
Then inspect the generated PNG with `read_file` to verify all 7 pixel monsters and 13 icons look crisp and recognizable.

- [ ] **Step 3: Commit deployer tool**

```bash
git add tools/deploy_pet.py
git commit -m "feat(tools): add Raw-Paste flow-controlled pyPet deployer"
```

- [ ] **Step 4: Deploy to pyClock and verify live hardware execution**

Run (outside sandbox for serial port access):
`/Users/zhaoyi/miniforge3/bin/python3 tools/deploy_pet.py --clean-legacy`
Expected:
- All 8 `pet/*.py` files uploaded with matching CRC32
- `VFS_FREE` > `1,900,000 / 2,097,152` bytes
- Boot log prints `pyPet boot ok; save=none species=egg` with zero tracebacks.

- [ ] **Step 5: Verify live memory headroom & reboot persistence on hardware**

Run a quick serial verification check on `/dev/cu.usbmodem1101` confirming:
1. Triggering an action + save creates `/pet_save.json`.
2. Hard-resetting the board prints `pyPet boot ok; save=primary` and preserves the saved pet state.
3. `gc.mem_free()` has comfortable headroom (`> 40,000` bytes).
