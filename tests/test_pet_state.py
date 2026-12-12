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

    def test_manual_sleep_override_respected_on_initial_sync_day_night(self):
        p = PetState({"stage": 1, "species": "baby_blob", "sleeping": True})
        # User manually wakes pet before first sync_day_night call
        p.perform_action("sleep")
        self.assertFalse(p.sleeping)
        self.assertTrue(p._manual_sleep_override)
        self.assertFalse(p.sync_day_night(23))
        self.assertFalse(p.sleeping)

    def test_acc_energy_resets_on_sleep_toggle(self):
        p = PetState({"stage": 1, "species": "baby_blob", "energy": 50})
        p.tick(1079)  # accumulate 1079s awake energy decay remainder
        self.assertEqual(p._acc_energy, 1079)
        p.perform_action("sleep")
        self.assertTrue(p.sleeping)
        self.assertEqual(p._acc_energy, 0)

        p.tick(359)  # accumulate 359s sleep recovery remainder
        self.assertEqual(p._acc_energy, 359)
        p._last_day_period = "night"
        self.assertTrue(p.sync_day_night(8))  # night -> day auto-wake
        self.assertFalse(p.sleeping)
        self.assertEqual(p._acc_energy, 0)

        p.tick(500)
        self.assertEqual(p._acc_energy, 500)
        self.assertTrue(p.sync_day_night(23))  # day -> night auto-sleep
        self.assertTrue(p.sleeping)
        self.assertEqual(p._acc_energy, 0)

    def test_hibernation_egg_stage_zero_and_idempotency(self):
        egg = PetState({"stage": 0, "species": "egg", "last_epoch": 10000})
        res = egg.apply_hibernation(10000 + 86400)
        self.assertFalse(res["applied"])
        self.assertEqual(res["offline_sec"], 86400)
        self.assertEqual(res["msg"], "")
        self.assertEqual(egg.last_epoch, 10000 + 86400)
        self.assertTrue(egg._hibernation_done)

        # Idempotent on same instance (adult/child too)
        pet = PetState({"stage": 1, "species": "baby_blob", "last_epoch": 10000})
        first = pet.apply_hibernation(10000 + 86400)
        self.assertTrue(first["applied"])
        second = pet.apply_hibernation(10000 + 172800)
        self.assertEqual(second, {"applied": False, "offline_sec": 0, "msg": ""})

    def test_rename_rejects_none_and_non_string(self):
        p = PetState({"name": "团子"})
        self.assertFalse(p.rename(None))
        self.assertFalse(p.rename(12345))
        self.assertFalse(p.rename("   "))
        self.assertEqual(p.name, "团子")


if __name__ == "__main__":
    unittest.main()
