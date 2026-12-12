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
