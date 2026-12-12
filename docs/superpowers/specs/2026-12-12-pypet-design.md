# pyPet：pyClock 复古彩屏拓麻歌子电子宠物设计文档

- **日期**：2026-12-12
- **目标硬件**：01Studio pyClock（`ESP32-C3-WROOM-02`，4 MB Flash / 2 MB LittleFS VFS，1.54" 240×240 IPS `tftlcd.LCD15`，背面单按键 `GPIO9`，蓝色 LED `GPIO2`，Type-C USB-Serial/JTAG）
- **底层固件**：`01Studio-pyClock-2022-03-25-1.bin`（`MicroPython v1.18`）

---

## 1. 目标与非目标

### 目标
1. 将 pyClock 改造为独立运行的**复古彩屏像素电子宠物（拓麻歌子风）**，彻底移除天气依赖。
2. **离线优先**：开机立即加载本地存档并渲染宠物画面，完全不阻塞等待网络；纯靠背面单按键即可完成全部养成操作。
3. **可选后台联网**：若存在已保存 Wi-Fi 配置，后台非阻塞连网，自动 NTP（UTC+8）对时同步日夜作息，并开启轻量局域网中文网页供手机/电脑互动、改名、查看成长日志与图鉴。
4. **断电防丢档与冬眠保护**：基于板载 2 MB LittleFS 实现双文件原子存档（含 CRC32 校验）与断电自动冬眠保护；生病可治、永不饿死或删档。
5. **四阶段进化链 + 永久图鉴**：蛋 → 幼体 → 成长期 → 4 种成年分支形态，依据照顾习惯分化，支持保留图鉴重新孵蛋收集。

### 非目标
- 不保留天气抓取功能；不修改原厂 `code/` 目录下的文件。
- 不支持声音/蜂鸣器、触摸屏、背光 PWM 调光（硬件原理图 `LEDA` 经 `5.1Ω` 直连 `3.3V`）或掉电本地时钟保持（硬件无纽扣电池）。

---

## 2. 玩法机制、数值模型与进化链

### 2.1 核心数值（范围 `0..100`，整数截断）
| 属性 | 含义 | 清醒衰减节奏 | 睡眠节奏 |
| --- | --- | --- | --- |
| `hunger` | 饱食度 | 每 `720s`（12 分钟）`-1` | 每 `1440s`（24 分钟）`-1` |
| `mood` | 心情值 | 每 `900s`（15 分钟）`-1`；若 `poop_count > 0` 则每 `450s` `-1` | 睡眠期间不衰减 |
| `hygiene` | 清洁度 | 每 `1200s`（20 分钟）`-1` | 每 `2400s`（40 分钟）`-1` |
| `energy` | 精力值 | 每 `1080s`（18 分钟）`-1` | 每 `360s`（6 分钟）`+1` |

- **便便机制**：清醒状态下每累计 `14400s`（4 小时）或每累计喂食 3 次（`feeds_since_poop >= 3`），地面新增 1 坨便便，上限 `poop_count = 3`。
- **生病与永生保护**：
  - 维护连续低状态计时器 `low_stat_sec`：当 `hunger < 15` 或 `hygiene < 15` 时累加，恢复后清零。
  - 当 `low_stat_sec >= 1800`（30 分钟）或 `poop_count == 3` 时，若当前未生病则置 `sick = True` 且 `care_mistakes += 1`（每次发病只记 1 次失误）。
  - 所有数值下限为 `0`，**永不致死、永不自动删档**。

### 2.2 互动动作（单按键与网页共用同一状态机）
| 动作 | 条件与行为 | 效果与反馈 |
| --- | --- | --- |
| `feed`（喂食） | 蛋阶段轻摇加速（`age_sec += 60`）；睡眠时提示睡意不进食；其余状态正常喂食 | `hunger +25`，`energy +3`，`feed_count += 1`，`feeds_since_poop += 1`，播放进食动画 |
| `play`（玩耍） | 蛋阶段轻摇加速（`age_sec += 60`）；睡眠/生病/`energy < 10` 时给出对应提示图标拒绝 | `mood +25`，`energy -8`，`hunger -4`，`play_count += 1`，播放玩耍与爱心动画 |
| `clean`（清洁） | 任意清醒或睡眠阶段可执行 | `poop_count = 0`，`hygiene +35`，`mood +5`，播放清扫闪光动画 |
| `heal`（治病） | 生病时治愈；健康时执行温和体检 | 治愈：`sick = False`，`low_stat_sec = 0`，`mood +10`，`hygiene = max(hygiene, 30)`，播放药丸与恢复动画 |
| `sleep`（睡觉/唤醒） | 蛋阶段不可睡眠；其余阶段切换 `sleeping` 状态 | 切换 `sleeping`，并记录 `manual_sleep_override` 直到下一个日夜切换点（`07:00` 或 `23:00`） |

### 2.3 四阶段像素进化链（约 2～3 天成年）
以累计活跃成长秒数 `age_sec`（通电运行期间每秒累加；断电冬眠期间不累加）推进进化：

1. **Stage 0 · 蛋（`egg` · 神秘蛋）**：`age_sec < 600`（10 分钟通电陪伴，可互动轻摇加速）。
2. **Stage 1 · 幼体（`baby_blob` · 小软团）**：`600 <= age_sec < 28800`（累计 8 小时）。
3. **Stage 2 · 成长期（`teen_hopper` · 跳跳兽）**：`28800 <= age_sec < 172800`（累计 48 小时）。
4. **Stage 3 · 成年（`age_sec >= 172800`，按优先级确定性分化，共 4 种）**：
   1. **`night_ghost`（熬夜小幽灵）**：在 NTP 对时有效后的夜间窗口（`23:00～06:59`）保持清醒累计 `night_awake_sec >= 14400`（4 小时），或 `night_awake_sec >= 7200` 且占 `age_sec >= 15%`。
   2. **`star_cat`（元气猫猫兽）**：`care_mistakes <= 2` 且 `play_count >= feed_count`。
   3. **`chubby_dino`（贪吃胖龙）**：`care_mistakes <= 4` 且 `feed_count > play_count`。
   4. **`chill_slime`（佛系史莱姆）**：以上条件均不满足时的默认兜底成年形态。

- **永久图鉴与重孵**：每次进化至 Stage 3 成年形态时，将当前成年 `species` 去重写入 `pokedex` 列表（共 4 种成年形态，对应详情页 `DEX X/4`）。通过网页端触发 `new_egg` 可在保留 `pokedex` 的前提下重置为新蛋（`stage=0, species="egg", age_sec=0`，初始数值 `hunger=80, mood=80, hygiene=90, energy=90`）。

---

## 3. 240×240 屏幕布局、像素渲染与硬件交互

### 3.1 画面分区（局部脏区刷新，零全屏闪烁）
屏幕使用 `tftlcd.LCD15(portrait=1)`，坐标系 `0..239 × 0..239`：

```text
┌───────────────────────────┐ y = 0..31    顶部状态栏（240×32，深灰底）
│ [WiFi] 14:25  [HGR条][MOD条] │  x=6 WiFi图标 | x=28 时间/天数 | x=116..232 饱食与心情迷你条
├───────────────────────────┤ y = 32..195  主舞台（240×164）
│   ☀ / 🌙   (天空 + 像素草地) │  y=32..167 日/夜天空，y=168..195 像素地面
│        [ 80×80 宠物 ]      │  居中 x=80, y=82 (±4px 弹跳)，20×20 精灵 4× 整数倍放大
│     💩     ✨/💤/🤒       │  右侧叠加状态气泡 x=170,y=62；地面最多 3 个便便槽位
├───────────────────────────┤ y = 196..239 底部 5 格动作栏（240×44）
│ [喂食][玩耍][清洁][治病][睡觉]│  5 格各 48×44，16×16×2=32×32 图标，选中项亮色边框
└───────────────────────────┘
```

- **详情页（长按 1.5s 切换）**：展示宠物名（ASCII/拼音或短标签）、阶段与形态英文代号、年龄（`Dd Hh Mm`）、4 项数值条（`HGR / MOD / HYG / ENG`）、下阶段进化进度条、图鉴数（`DEX X/4`）、联网状态与局域网 IP（`http://<ip>` 或 `OFFLINE`）。
- **AP 配网提示页（超长按 6s 触发）**：清晰展示热点名 `pyPet-Setup`、配网地址 `192.168.4.1` 与按键退出提示。

### 3.2 RGB565 像素引擎设计
- `sprites.py` 采用紧凑 4-bit 索引调色板（每像素 1 个十六进制字符，`'0'` 为透明色直接透出当前背景色，`'1'..'f'` 映射至 RGB565 小端 2 字节值）：
  - 7 种形象（`egg`, `baby_blob`, `teen_hopper`, `star_cat`, `chubby_dino`, `night_ghost`, `chill_slime`），每种 2 帧基础动画（待机/跃动），叠加通用睡眠闭眼/特效气泡与 5 个动作图标、日/月/便便/爱心/药丸/扫把/Wi-Fi 图标。
- `renderer.py` 在初始化时一次性分配单块固定 `bytearray(80 * 80 * 2)`（`12,800` 字节），借助 `memoryview` 复用绘制宠物（80×80）、图标（32×32 / 16×16），直接调用 `d.write_buf()` 刷新，避免循环中创建临时 `bytearray` 导致 ESP32-C3 堆碎片。

### 3.3 单按键（`GPIO9`）与蓝灯（`GPIO2`）
- **按键状态机（`input_hal.py`，20 Hz 轮询，30 ms 消抖）**：
  - 按下时长 `< 1000 ms` 抬起：开启 `350 ms` 双击窗口；窗口内再短按一次触发 `DOUBLE_CLICK`（执行当前选中动作），窗口超时未再按触发 `SHORT_CLICK`（移动底部光标）。
  - 按下时长 `1000 ms <= t < 6000 ms` 抬起：触发 `LONG_PRESS`（在主界面 ↔ 详情页之间切换；若处于 AP 配网页则退出回主界面）。
  - 持续按住达到 `6000 ms`：立即触发 `VERY_LONG_PRESS` 并标记“忽略本次抬起”（蓝灯快闪提示已触发，进入临时 `pyPet-Setup` Wi-Fi 配网模式，**绝不删除宠物存档**）。
- **蓝灯提示优先级（`GPIO2`）**：
  1. `AP_SETUP`：200 ms 周期快闪
  2. `EVENT_FLASH`：互动成功或进化时轻闪 2 下（120 ms 亮 / 120 ms 灭）
  3. `ALERT`：生病或 `hunger < 15` 时低频慢闪（150 ms 亮 / 2850 ms 灭）
  4. 其余时间保持熄灭

---

## 4. 持久化存档、断电冬眠与后台 Wi-Fi / 局域网网页

### 4.1 双文件原子存档（`storage.py`）
- 文件路径：`/pet_save.json`（主档）、`/pet_save.bak`（备份）、`/pet_save.tmp`（临时写入文件）。
- 存档字段（`schema_version: 1`）：
  ```json
  {
    "schema_version": 1,
    "data": {
      "name": "小团子",
      "stage": 1,
      "species": "baby_blob",
      "age_sec": 3600,
      "hunger": 80,
      "mood": 82,
      "hygiene": 90,
      "energy": 85,
      "poop_count": 0,
      "sick": false,
      "sleeping": false,
      "low_stat_sec": 0,
      "feeds_since_poop": 1,
      "care_mistakes": 0,
      "feed_count": 4,
      "play_count": 5,
      "night_awake_sec": 0,
      "pokedex": [],
      "last_epoch": 1797084000,
      "logs": ["[12-12 22:00] 破壳啦！变成小软团"]
    },
    "crc32": 1234567890
  }
  ```
- **原子保存流程**：序列化 `data`（确定性排序键）计算 `crc32` → 写入 `/pet_save.tmp` 并关闭 → 读回验证 JSON 与 `crc32` 一致 → 若 `/pet_save.json` 存在则先删旧 `/pet_save.bak` 并将主档重命名为 `/pet_save.bak` → 将 `/pet_save.tmp` 重命名为 `/pet_save.json`。
- **启动加载回退**：优先读取并校验 `/pet_save.json`；若缺失或校验失败自动回退校验 `/pet_save.bak`；两者均无效时创建全新蛋存档。
- **写盘节流**：互动后防抖 `3s` 落盘；进化/生病/重孵/改名立即落盘；平时每 `900s`（15 分钟）定时自动保存一次。

### 4.2 断电冬眠结算与日夜作息
- **断电冬眠（`apply_hibernation(now_epoch)`）**：
  - 每次上电仅在首次 NTP 校时成功后执行一次（前提：`last_epoch > 0` 且 `now_epoch - last_epoch >= 600`）。
  - 结算规则（保护宠物不被断电饿病）：
    - `hunger`：若当前 `hunger > 30`，则 `hunger = max(30, hunger - min(10, offline_sec // 7200))`；若原本 `<= 30` 则保持不变
    - `mood`：若当前 `mood > 25`，则 `mood = max(25, mood - min(15, offline_sec // 3600 + 3))`；若原本 `<= 25` 则保持不变
    - `energy = min(100, energy + 20)`
    - `poop_count` 与 `sick` 保持不变
    - 追加中文日志 `"冬眠醒来，好想你！"` 并在屏幕显示短暂爱心/醒来气泡，随后更新 `last_epoch = now_epoch` 并保存。
  - 若设备一直离线（无 NTP），则按通电后的 `ticks_ms` 推进成长，断电重启无缝续接上次保存的状态。
- **日夜作息**：
  - NTP 有效时，本地时间 `07:00～22:59` 为白天背景，`23:00～06:59` 为夜间星空背景；跨入 `23:00` 自动哄睡、跨入 `07:00` 自动醒来（玩家手动切换 `sleep` 产生的 `manual_sleep_override` 在下次跨越 `07:00` / `23:00` 时自动清除）。
  - 未对时默认白天背景，玩家可随时手动切换睡觉/唤醒。

### 4.3 非阻塞 Wi-Fi、NTP 与局域网互动网页（`net_web.py`）
- **Wi-Fi 配置兼容**：优先读 `/wifi.json`（`{"SSID": "...", "PASSWORD": "..."}`），若不存在则兼容读取原有 `/wifi.txt`。
- **非阻塞联网状态机**：
  - `IDLE` → 有配置则进入 `CONNECTING`（启动 STA 连接，超时 `15s` 不阻塞渲染与按键）→ 连接成功后尝试一次 NTP 对时（`ntp1.aliyun.com` 失败回退 `pool.ntp.org`，单次超时 `2s`），随后绑定 80 端口非阻塞监听进入 `ONLINE`；
  - 若无配置或连接失败则进入 `OFFLINE`，每 `600s` 在后台轻试重连一次。
- **按需临时 AP 配网（超长按 6s）**：启动开放热点 `pyPet-Setup`（`192.168.4.1`），提供极简配网表单，提交成功保存 `/wifi.json` 后退出 AP 并尝试 STA 联网；超时 180 秒或按键长按可随时退出回宠物界面。
- **局域网中文网页（`http://<设备IP>/`）**：
  - 纯内嵌响应式单页 HTML/CSS/JS（约 5 KB，零外链 CDN，按 `<= 1024 B` 分块发送防大字符串 OOM）。
  - 接口清单：
    - `GET /`：中文互动控制台（展示宠物名称、阶段/形态、成长进度、4 项状态条、图鉴列表、最近 8 条中文日志）
    - `GET /api/state`：返回完整实时状态 JSON
    - `POST /api/action`（支持查询参数 `?type=feed|play|clean|heal|sleep` 或 JSON 请求体 `{"action": "..."}`）：执行互动并同步触发屏幕动画
    - `POST /api/rename`（JSON `{"name": "..."}`，UTF-8 限 1～16 字符）：更新宠物名字并落盘
    - `POST /api/new_egg`（JSON `{"confirm": true}`）：保留 `pokedex` 重新孵蛋
    - `POST /api/debug_boost`（JSON `{"seconds": 3600}`，网页默认折叠的体验工具）：手动推进成长时长用于体验破壳/进化

---

## 5. 代码模块结构与容错策略

### 5.1 仓库目录布局
```text
PyClock/
├── code/                     # 原厂天气时钟代码（保持不变）
├── firmware/                 # 原厂 MicroPython 固件（保持不变）
├── pet/                      # 新增：部署到板载根目录的电子宠物应用
│   ├── boot.py
│   ├── main.py               # 主循环协调器（~20 Hz 输入 / 2~4 FPS 动画 / 1 Hz 数值 / 非阻塞网络）
│   ├── pet_state.py          # 纯 Python 状态机、数值、进化与冬眠逻辑
│   ├── storage.py            # 双文件原子持久化与 Wi-Fi 配置读写
│   ├── sprites.py            # 4-bit 像素精灵、调色板与小图标
│   ├── renderer.py           # 固定缓冲 RGB565 局部渲染器
│   ├── input_hal.py          # GPIO9 单按键时序状态机与 GPIO2 蓝灯控制
│   └── net_web.py            # 非阻塞 Wi-Fi、NTP、80 端口 HTTP 服务与临时 AP 配网
├── tests/                    # 新增：Mac 端 pytest 单元测试
│   ├── test_pet_state.py
│   ├── test_storage.py
│   ├── test_input_hal.py
│   └── test_web_router.py
└── tools/                    # 新增：本机部署与像素预览工具
    ├── deploy_pet.py         # Raw-Paste 流控部署脚本（清理旧素材、上传 pet/、全量 CRC32 校验）
    └── preview_sprites.py    # 在 Mac 上导出所有形态的像素预览拼图用于视觉自检
```

### 5.2 容错与资源保护
- **防堆碎片与 OOM**：渲染器固定复用 12.8 KB `bytearray`；HTTP 响应分块发送且每次请求后立即关闭连接；主循环当 `gc.mem_free() < 25000` 时主动触发 `gc.collect()`。
- **保留串口调试通道**：全代码禁止裸 `except:`，只捕获 `except Exception:`，确保 `KeyboardInterrupt`（`Ctrl-C`）随时能正常中断进 REPL；看门狗设为宽松 `WDT(timeout=60000)` 并在启动 2 秒后再开启，主循环持续喂狗。
- **网络与协议隔离**：`select.poll` 每轮最多处理 1 个客户端连接，单次 socket 读写超时 `1.5s`，任何网络异常局部捕获，不中断动画与按键交互。

---

## 6. 验证与测试方案

1. **Mac 端单元测试（`pytest`）**：
   - `test_pet_state.py`：各数值衰减与睡眠减速、便便生成与生病触发、永不致死下限、5 种互动动作边界（蛋/睡眠/生病/低精力）、4 种成年进化分支判定与图鉴保留、断电冬眠结算及日夜覆盖逻辑。
   - `test_storage.py`：正常保存/加载、主档被截断或 CRC 损坏时自动回退 `.bak`、双档缺失时新建默认蛋、`wifi.json` 与 `wifi.txt` 兼容读取。
   - `test_input_hal.py`：消抖、短按、350 ms 双击窗口、1.5 s 长按、6 s 超长按即时触发时序。
   - `test_web_router.py`：`/api/state`、`/api/action`、`/api/rename`、`/api/new_egg`、`/api/debug_boost` 及非法请求返回 `400/404`。
2. **像素视觉自检**：运行 `tools/preview_sprites.py` 生成 7 种形态与动作图标的拼图，人工目视检查比例、轮廓和配色清晰度。
3. **真机部署与验收**：
   - 使用 `tools/deploy_pet.py` 刷入 `pet/` 到 pyClock，全量校验文件大小与 CRC32；
   - 复位后检查串口启动日志、无报错进入主循环、监测运行态 `gc.mem_free()` 余量；
   - 实测软/硬复位后 `/pet_save.json` 正确恢复，并在连网情况下实测 `GET /api/state` 与 `POST /api/action` 端到端响应。
