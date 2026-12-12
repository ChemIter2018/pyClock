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
    """Return unsigned 32-bit CRC32 for the given bytes."""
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
    """Double-file atomic JSON persistence store with CRC32 verification."""

    def __init__(self, base_dir="/"):
        self.base_dir = base_dir
        self.primary = _join(base_dir, "pet_save.json")
        self.backup = _join(base_dir, "pet_save.bak")
        self.tmp = _join(base_dir, "pet_save.tmp")

    def save(self, data_dict):
        """Write payload to tmp, verify CRC32 readback, rotate primary to backup, and promote tmp."""
        try:
            payload_str = canonical_json(data_dict)
            crc = crc32_bytes(payload_str.encode("utf-8"))
            envelope = '{"schema_version":%d,"data":%s,"crc32":%d}' % (SCHEMA_VERSION, payload_str, crc)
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
        """Load and verify state from primary, backup, or tmp; return (data, source)."""
        for path, label in ((self.primary, "primary"), (self.backup, "backup"), (self.tmp, "tmp")):
            data = _read_and_verify(path)
            if data is not None:
                return data, label
        return None, "none"


def load_wifi_config(base_dir="/"):
    """Load Wi-Fi credentials from wifi.json or legacy wifi.txt."""
    for fname in ("wifi.json", "wifi.txt"):
        path = _join(base_dir, fname)
        if not _exists(path):
            continue
        try:
            with open(path, "r") as f:
                obj = json.loads(f.read())
            if not isinstance(obj, dict):
                continue
            raw_ssid = obj.get("SSID")
            if not isinstance(raw_ssid, str):
                continue
            ssid = raw_ssid.strip()
            raw_pwd = obj.get("PASSWORD", "")
            pwd = "" if raw_pwd is None else str(raw_pwd)
            if ssid:
                return {"SSID": ssid, "PASSWORD": pwd}
        except Exception:
            continue
    return None


def save_wifi_config(ssid, password, base_dir="/"):
    """Atomically write Wi-Fi credentials to wifi.json without touching pet_save.*."""
    if ssid is None or not isinstance(ssid, str):
        return False
    ssid = ssid.strip()
    if not ssid:
        return False
    pwd = "" if password is None else str(password)
    tmp_path = _join(base_dir, "wifi.json.tmp")
    dst_path = _join(base_dir, "wifi.json")
    try:
        payload = canonical_json({"SSID": ssid, "PASSWORD": pwd})
        with open(tmp_path, "w") as f:
            f.write(payload)
        _safe_remove(dst_path)
        os.rename(tmp_path, dst_path)
        return True
    except Exception:
        _safe_remove(tmp_path)
        return False
