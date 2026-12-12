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

POOP_SLOTS = ((16, 136), (198, 136), (162, 136))
BUF_BYTES = 240 * 16 * 2
MAX_STRIP_BYTES = BUF_BYTES


class Renderer:
    def __init__(self, lcd):
        self.d = lcd
        self._buf = bytearray(BUF_BYTES)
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

    def _fill_rect(self, x, y, w, h, color):
        if w <= 0 or h <= 0:
            return
        lo, hi = rgb565_le(color[0], color[1], color[2])
        row_bytes = w * 2
        buf = self._buf
        for i in range(0, row_bytes, 2):
            buf[i] = lo
            buf[i + 1] = hi
        strip_h = min(h, BUF_BYTES // row_bytes)
        for r in range(1, strip_h):
            off = r * row_bytes
            buf[off : off + row_bytes] = buf[0:row_bytes]
        for dy in range(0, h, strip_h):
            cur_h = min(strip_h, h - dy)
            self.d.write_buf(self._mv[: w * cur_h * 2], x, y + dy, w, cur_h)

    def _draw_border(self, x, y, w, h, color, border=1):
        if w <= 0 or h <= 0 or border <= 0:
            return
        b = min(border, w, h)
        self._fill_rect(x, y, w, b, color)
        if h > b:
            bot_h = min(b, h - b)
            self._fill_rect(x, y + h - bot_h, w, bot_h, color)
        inner_h = h - 2 * b
        if inner_h > 0:
            self._fill_rect(x, y + b, b, inner_h, color)
            if w > b:
                right_w = min(b, w - b)
                self._fill_rect(x + w - right_w, y + b, right_w, inner_h, color)

    def _blit_grid(self, grid, x, y, scale, bg_rgb):
        h_cells = len(grid)
        w_cells = len(grid[0])
        w_px = w_cells * scale
        row_bytes_len = w_px * 2
        rows_per_strip = max(1, (BUF_BYTES // row_bytes_len) // scale)
        bg_lo, bg_hi = rgb565_le(bg_rgb[0], bg_rgb[1], bg_rgb[2])
        buf = self._buf
        for start_row in range(0, h_cells, rows_per_strip):
            end_row = min(h_cells, start_row + rows_per_strip)
            idx = 0
            for r in range(start_row, end_row):
                row = grid[r]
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
                for _ in range(scale - 1):
                    buf[idx : idx + row_bytes_len] = buf[row_start : row_start + row_bytes_len]
                    idx += row_bytes_len
            strip_h_px = (end_row - start_row) * scale
            self.d.write_buf(self._mv[: w_px * strip_h_px * 2], x, y + start_row * scale, w_px, strip_h_px)

    def _draw_mini_bar(self, x, y, w, h, val, color):
        self._fill_rect(x + 1, y + 1, w - 2, h - 2, BLACK)
        self._draw_border(x, y, w, h, WHITE, border=1)
        inner_w = max(0, int((w - 2) * val / 100))
        if inner_w > 0:
            self._fill_rect(x + 1, y + 1, inner_w, h - 2, color)

    def _draw_top_bar(self, pet, wifi_online, time_str):
        key = (wifi_online, time_str, pet.hunger, pet.mood, pet.hygiene, pet.energy)
        if key == self._k_top:
            return
        self._k_top = key
        self._fill_rect(0, 0, 240, 32, BAR_BG)
        self._blit_grid(ICONS["wifi_on" if wifi_online else "wifi_off"], 6, 8, 1, BAR_BG)
        self.d.printStr(time_str[:6] or "--:--", 28, 8, WHITE, backcolor=BAR_BG, size=2)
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
        self._fill_rect(0, 32, 240, 136, sky)
        self._fill_rect(0, 168, 240, 28, grass)
        self._blit_grid(ICONS["moon" if is_night else "sun"], 12, 42, 2, sky)
        if is_night:
            for sx, sy in ((64, 48), (112, 42), (186, 50), (212, 74)):
                self._fill_rect(sx, sy, 3, 3, GOLD)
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
        self._fill_rect(80, 78, 80, 6, sky)
        self._fill_rect(80, 160, 80, 8, sky)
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
            self._fill_rect(172, 60, 32, 32, sky)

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
                self._fill_rect(px, py, 32, 32, sky)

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
            self._fill_rect(x, 196, 48, 44, bg_col)
            if sel:
                self._draw_border(x + 1, 197, 46, 42, border_col, border=2)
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
        self._k_detail = key

        self._fill_rect(0, 0, 240, 240, CARD_BG)
        sp_label = "STG%d %s" % (pet.stage, SPECIES_EN.get(pet.species, pet.species.upper()))
        self.d.printStr(sp_label, 10, 10, GOLD, backcolor=CARD_BG, size=2)

        hrs = pet.age_sec // 3600
        mins = (pet.age_sec % 3600) // 60
        days = hrs // 24
        self.d.printStr("AGE %dd %02dh %02dm" % (days, hrs % 24, mins), 10, 36, WHITE, backcolor=CARD_BG, size=2)

        rows = (
            ("HGR", pet.hunger, ORANGE),
            ("MOD", pet.mood, GREEN),
            ("HYG", pet.hygiene, CYAN),
            ("ENG", pet.energy, GOLD),
        )
        for idx, (lbl, val, col) in enumerate(rows):
            y = 66 + idx * 24
            self.d.printStr(lbl, 10, y, WHITE, backcolor=CARD_BG, size=2)
            self._draw_mini_bar(60, y + 3, 126, 12, val, col if val >= 20 else RED)
            self.d.printStr("%3d" % val, 192, y, WHITE, backcolor=CARD_BG, size=2)

        nxt = pet.next_evo_sec()
        pct = 100 if nxt == 0 else min(100, int(pet.age_sec * 100 / nxt))
        self.d.printStr("EVO", 10, 166, WHITE, backcolor=CARD_BG, size=2)
        self._draw_mini_bar(60, 169, 126, 12, pct, (184, 134, 246))
        self.d.printStr("%3d%%" % pct, 190, 166, WHITE, backcolor=CARD_BG, size=2)

        self.d.printStr("DEX %d/%d" % (len(pet.pokedex), len(ADULT_SPECIES)), 10, 192, CYAN, backcolor=CARD_BG, size=2)
        net_txt = ip if (wifi_online and ip) else "OFFLINE"
        self.d.printStr(net_txt[:18], 10, 216, GREEN if wifi_online else GRAY, backcolor=CARD_BG, size=2)

    def render_ap_setup(self, ssid, ip):
        if self._mode == "ap_setup":
            return
        self.invalidate()
        self._mode = "ap_setup"
        self.d.fill(CARD_BG)
        self.d.printStr("WIFI SETUP", 36, 20, GOLD, backcolor=CARD_BG, size=3)
        self.d.printStr("1.Connect AP:", 12, 74, WHITE, backcolor=CARD_BG, size=2)
        self.d.printStr(ssid[:18], 12, 100, CYAN, backcolor=CARD_BG, size=2)
        self.d.printStr("2.Open Browser:", 12, 136, WHITE, backcolor=CARD_BG, size=2)
        self.d.printStr("http://" + ip, 12, 162, GREEN, backcolor=CARD_BG, size=2)
        self.d.printStr("Hold 1s to Exit", 12, 206, GRAY, backcolor=CARD_BG, size=2)
