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
            if period == "night" and not self.sleeping and not self._manual_sleep_override:
                self.sleeping = True
                self._acc_energy = 0
                return True
            return False
        if period != self._last_day_period:
            self._last_day_period = period
            self._manual_sleep_override = False
            if period == "night" and not self.sleeping:
                self.sleeping = True
                self._acc_energy = 0
                self.add_log("夜深了，乖乖睡觉", time_label)
                return True
            if period == "day" and self.sleeping:
                self.sleeping = False
                self._acc_energy = 0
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
            self._acc_energy = 0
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
        if offline_sec < 600 or self.stage == 0:
            return {"applied": False, "offline_sec": offline_sec, "msg": ""}

        if self.hunger > 30:
            self.hunger = max(30, self.hunger - min(10, offline_sec // 7200))
        if self.mood > 25:
            self.mood = max(25, self.mood - min(15, offline_sec // 3600 + 3))
        self.energy = _clamp(self.energy + 20)
        self.add_log("冬眠醒来，好想你！", time_label)
        return {"applied": True, "offline_sec": offline_sec, "msg": "冬眠醒来，好想你！"}

    def rename(self, new_name):
        if new_name is None or not isinstance(new_name, str):
            return False
        cleaned = new_name.strip()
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
