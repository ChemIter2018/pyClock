"""Deploy pet/ MicroPython application to 01Studio pyClock with Raw-Paste flow control and CRC32 check."""
import argparse
import base64
import json
import os
import time
import zlib

try:
    import serial
except ImportError:
    serial = None

REPO_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PET_DIR = os.path.join(REPO_DIR, "pet")
DEFAULT_PORT = "/dev/cu.usbmodem1101"
LEGACY_WEATHER_PATHS = ("/data", "/libs", "/ui", "/README.md")


def collect_pet_files(pet_dir=PET_DIR):
    """Return sorted (local_path, remote_path) tuples for pet/*.py, skipping __init__.py and placing main.py last."""
    files = []
    for fn in sorted(os.listdir(pet_dir)):
        if fn.endswith(".py") and fn != "__init__.py":
            files.append((os.path.join(pet_dir, fn), "/" + fn))
    files.sort(key=lambda item: (item[1] == "/main.py", item[1]))
    return files


class RawPasteBoard:
    """MicroPython Raw-Paste (\x05A\x01) serial transport with automatic raw-REPL fallback."""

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
        """Open serial port, interrupt running code (with RTS reset fallback), and enter raw REPL."""
        if serial is None:
            raise RuntimeError("pyserial is required to connect over serial (install pyserial)")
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
        """Execute Python snippet in raw-paste mode (with fallback to 64-byte chunked raw REPL)."""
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
        """Write binary payload to remote_path on the MicroPython filesystem."""
        self.ex_ok(f"import ubinascii\n__f=open({remote_path!r},'wb')")
        for i in range(0, len(data), chunk):
            b64 = base64.b64encode(data[i : i + chunk]).decode()
            self.ex_ok(f"__f.write(ubinascii.a2b_base64(b'{b64}'))")
        self.ex_ok("__f.close()\ndel __f")

    def file_size_and_crc32(self, remote_path):
        """Return (size_bytes, crc32_uint32) for remote_path on the board."""
        out = self.ex_ok(
            f"import os,ubinascii\n__st=os.stat({remote_path!r})\n"
            f"__f=open({remote_path!r},'rb')\n__c=0\n"
            "while True:\n    __b=__f.read(2048)\n    if not __b: break\n    __c=ubinascii.crc32(__b,__c)\n"
            "__f.close()\ndel __f\nprint('SIZE', __st[6])\nprint('CRC', __c)\n",
            timeout=60.0,
        ).decode("utf-8", "replace")
        bsize = None
        bcrc = None
        for line in out.splitlines():
            if line.startswith("SIZE "):
                bsize = int(line.split()[1])
            elif line.startswith("CRC "):
                bcrc = int(line.split()[1]) & 0xFFFFFFFF
        if bsize is None or bcrc is None:
            raise RuntimeError(f"Missing SIZE/CRC output: {out!r}")
        return bsize, bcrc

    def crc32(self, remote_path):
        """Return unsigned 32-bit CRC of remote_path on the board."""
        _, bcrc = self.file_size_and_crc32(remote_path)
        return bcrc

    def clean_legacy_weather_files(self):
        """Remove legacy weather-clock files while preserving /pet_save.* and /wifi.*."""
        targets = repr(LEGACY_WEATHER_PATHS)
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
            f"for target in {targets}:\n"
            "    rmrf(target)\n"
            "print('CLEANED')\n"
        )
        self.ex_ok(code, timeout=30.0)

    def reset_and_tail(self, seconds=4.0):
        """Hard-reset board into normal flash boot and capture serial output."""
        self.s.write(b"\x02")
        self.raw = False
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
        """Exit raw REPL if active and close serial port."""
        try:
            if self.s:
                if self.raw:
                    self.s.write(b"\x02")
                    self.raw = False
                self.s.close()
                self.s = None
        except Exception:
            pass


def verify_uploaded_file(board, remote_path, data):
    """Verify remote file size and CRC32 match local bytes."""
    lcrc = zlib.crc32(data) & 0xFFFFFFFF
    bsize, bcrc = board.file_size_and_crc32(remote_path)
    if bsize != len(data):
        raise RuntimeError(f"Size mismatch on {remote_path}: board={bsize} local={len(data)}")
    if bcrc != lcrc:
        raise RuntimeError(f"CRC mismatch on {remote_path}: board={hex(bcrc)} local={hex(lcrc)}")
    return bsize, bcrc


def main():
    ap = argparse.ArgumentParser(description="Deploy pyPet to pyClock")
    ap.add_argument("--port", default=DEFAULT_PORT)
    ap.add_argument("--clean-legacy", action="store_true", help="Remove legacy weather-clock files (/data,/libs,/ui,/README.md)")
    ap.add_argument("--write-wifi", nargs=2, metavar=("SSID", "PASSWORD"), help="Write /wifi.json on board")
    ap.add_argument("--no-reset", action="store_true")
    args = ap.parse_args()

    files = collect_pet_files(PET_DIR)

    b = RawPasteBoard(args.port)
    try:
        b.connect()
        if args.clean_legacy:
            b.clean_legacy_weather_files()
            print("Cleaned legacy weather assets")

        if args.write_wifi:
            ssid, pwd = args.write_wifi
            payload = json.dumps({"SSID": ssid, "PASSWORD": pwd}).encode("utf-8")
            b.write_file("/wifi.json", payload)
            verify_uploaded_file(b, "/wifi.json", payload)
            print("Wrote /wifi.json for SSID:", ssid)

        for idx, (lp, rp) in enumerate(files, 1):
            with open(lp, "rb") as f:
                data = f.read()
            t0 = time.time()
            b.write_file(rp, data)
            bsize, bcrc = verify_uploaded_file(b, rp, data)
            print(f"[{idx}/{len(files)}] OK {rp} ({bsize} B, crc={hex(bcrc)}, {time.time()-t0:.2f}s)")

        out = b.ex_ok(
            "import os\nsv=os.statvfs('/')\nprint('LS:', os.listdir('/'))\nprint('VFS_FREE:', sv[0]*sv[3], '/', sv[0]*sv[2])"
        ).decode()
        print(out.strip())

        if not args.no_reset:
            log = b.reset_and_tail(4.5)
            print("--- BOOT LOG ---")
            print(log)
    finally:
        b.close()


if __name__ == "__main__":
    main()
