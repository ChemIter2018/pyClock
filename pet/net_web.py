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


_HEX = "0123456789abcdefABCDEF"


def _ticks_diff(a, b):
    if hasattr(time, "ticks_diff"):
        return time.ticks_diff(a, b)
    return a - b


def _safe_decode(raw):
    try:
        return raw.decode("utf-8")
    except UnicodeError:
        return "".join(chr(b) if b < 128 else "?" for b in raw)


def _unquote(s):
    s = s.replace("+", " ")
    out = bytearray()
    i = 0
    n = len(s)
    while i < n:
        if s[i] == "%" and i + 2 < n:
            h = s[i + 1 : i + 3]
            if h[0] in _HEX and h[1] in _HEX:
                out.append(int(h, 16))
                i += 3
                continue
        out.extend(s[i].encode("utf-8"))
        i += 1
    return _safe_decode(out)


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
    """Parse raw HTTP request bytes into (method, path, query_dict, body_bytes)."""
    sep = raw_bytes.find(b"\r\n\r\n")
    if sep < 0:
        head, body = raw_bytes, b""
    else:
        head, body = raw_bytes[:sep], raw_bytes[sep + 4 :]
    lines = _safe_decode(head).split("\r\n")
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
    """Testable HTTP route dispatcher for LAN dashboard and AP setup."""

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
            if res["changed"]:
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
            try:
                sec = int(data.get("seconds", 0))
            except (ValueError, TypeError):
                sec = 0
            if sec <= 0 or sec > 300000:
                return _json_resp(400, {"ok": False, "msg": "时长参数非法"})
            res = self.pet.debug_boost(sec, now_epoch=now_epoch, time_label=time_label)
            self._notify("heart", True)
            msg = "触发进化啦！" if res["evolved"] else "已加速成长"
            return _json_resp(200, {"ok": True, "msg": msg, "state": self._state()})

        return _json_resp(404, {"ok": False, "msg": "Not Found"})

    def handle_ap(self, method, path, query, body):
        if method == "POST" and path == "/save_wifi":
            form = _parse_qs(_safe_decode(body))
            ssid = form.get("ssid", "").strip()
            pwd = form.get("password", "")
            if not ssid:
                return 400, "text/plain; charset=utf-8", [b"Missing SSID"], False
            if self.on_save_wifi is None:
                ok = save_wifi_config(ssid, pwd)
            else:
                ok = bool(self.on_save_wifi(ssid, pwd))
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

    def enter_ap_setup(self, now_ms=0):
        try:
            import network

            self._close_server()
            if self._wlan:
                try:
                    self._wlan.active(False)
                except Exception:
                    pass
            self.wifi_online = False
            self.ip = ""
            self._ap = network.WLAN(network.AP_IF)
            self._ap.active(True)
            self._ap.config(essid=AP_SSID, authmode=0)
            self._start_http()
            self.ap_active = True
            self._ap_start_ms = now_ms
            self._state = "AP_SETUP"
        except Exception:
            if self._ap:
                try:
                    self._ap.active(False)
                except Exception:
                    pass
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
                for line in _safe_decode(raw[:sep]).split("\r\n")[1:]:
                    if line.lower().startswith("content-length:"):
                        try:
                            clen = min(2048, max(0, int(line.split(":", 1)[1].strip())))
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
            time.sleep(0.08)
            self.exit_ap_setup(now_ms)
            return True
        return False

    def poll(self, now_ms):
        res = {"ntp_just_synced": False, "wifi_changed": False, "ap_exited": False}
        if self.ap_active:
            if _ticks_diff(now_ms, self._ap_start_ms) >= AP_TIMEOUT_MS:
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
            elif _ticks_diff(now_ms, self._state_ms) >= 15000:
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
            if _ticks_diff(now_ms, self._state_ms) >= 600000:
                self.start_background(now_ms)

        return res
