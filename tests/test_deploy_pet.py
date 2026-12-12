import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import deploy_pet  # noqa: E402


class _FakeSerial:
    def __init__(self, script_handler):
        self.handler = script_handler
        self.tx = bytearray()
        self.rx = bytearray()
        self.dtr = False
        self.rts = False
        self.closed = False

    @property
    def in_waiting(self):
        return len(self.rx)

    def reset_input_buffer(self):
        self.rx.clear()

    def write(self, data):
        self.tx.extend(data)
        self.handler(self, data)
        return len(data)

    def read(self, n=1):
        if not self.rx:
            return b""
        out = bytes(self.rx[:n])
        del self.rx[:n]
        return out

    def close(self):
        self.closed = True


class TestDeployPet(unittest.TestCase):
    def test_collect_pet_files_skips_init_and_puts_main_last(self):
        with tempfile.TemporaryDirectory() as td:
            for name in ("__init__.py", "main.py", "storage.py", "boot.py", "notes.txt"):
                with open(os.path.join(td, name), "w", encoding="utf-8") as f:
                    f.write("# " + name)
            files = deploy_pet.collect_pet_files(td)
        remote_names = [rp for _, rp in files]
        self.assertEqual(remote_names, ["/boot.py", "/storage.py", "/main.py"])

    def test_raw_paste_flow_control_and_fallback(self):
        # Raw-paste mode with 64-byte window
        state = {"stage": "init", "code": bytearray()}

        def raw_paste_handler(ser, data):
            if state["stage"] == "init" and data == b"\x05A\x01":
                ser.rx.extend(b"R\x01\x40\x00")
                state["stage"] = "recv"
            elif state["stage"] == "recv":
                if data.endswith(b"\x04"):
                    state["code"].extend(data[:-1])
                    ser.rx.extend(b"\x04OUT\x04\x04>")
                    state["stage"] = "done"
                else:
                    state["code"].extend(data)
                    ser.rx.extend(b"\x01")

        board = deploy_pet.RawPasteBoard()
        board.s = _FakeSerial(raw_paste_handler)
        board.raw = True
        payload = "x = '" + ("a" * 150) + "'\n"
        out = board.ex_ok(payload)
        self.assertEqual(out, b"OUT")
        self.assertEqual(bytes(state["code"]).decode("utf-8"), payload)

        # Fallback mode when device replies R\x00>
        fb_state = {"stage": "init", "code": bytearray()}

        def fallback_handler(ser, data):
            if fb_state["stage"] == "init" and data == b"\x05A\x01":
                ser.rx.extend(b"R\x00>")
                fb_state["stage"] = "recv"
            elif fb_state["stage"] == "recv":
                if data == b"\x04":
                    ser.rx.extend(b"OKFALLBACK\x04\x04>")
                    fb_state["stage"] = "done"
                else:
                    fb_state["code"].extend(data)

        board2 = deploy_pet.RawPasteBoard()
        board2.s = _FakeSerial(fallback_handler)
        board2.raw = True
        out2 = board2.ex_ok("print(1)")
        self.assertEqual(out2, b"FALLBACK")
        self.assertEqual(bytes(fb_state["code"]), b"print(1)")

    def test_verify_uploaded_file_checks_size_and_crc32(self):
        data = b"hello pypet\n"
        crc = zlib.crc32(data) & 0xFFFFFFFF

        class _BoardStub:
            def __init__(self, sz, c):
                self.sz = sz
                self.c = c

            def file_size_and_crc32(self, remote_path):
                return self.sz, self.c

        self.assertEqual(deploy_pet.verify_uploaded_file(_BoardStub(len(data), crc), "/main.py", data), (len(data), crc))
        with self.assertRaises(RuntimeError):
            deploy_pet.verify_uploaded_file(_BoardStub(len(data) - 1, crc), "/main.py", data)
        with self.assertRaises(RuntimeError):
            deploy_pet.verify_uploaded_file(_BoardStub(len(data), crc ^ 1), "/main.py", data)

    def test_clean_legacy_preserves_pet_save_and_wifi(self):
        captured = []

        class _BoardSub(deploy_pet.RawPasteBoard):
            def ex_ok(self, code, timeout=30.0):
                captured.append(code)
                return b"CLEANED\n"

        _BoardSub().clean_legacy_weather_files()
        self.assertEqual(len(captured), 1)
        for target in ("/data", "/libs", "/ui", "/README.md"):
            self.assertIn(target, captured[0])
        self.assertNotIn("pet_save", captured[0])
        self.assertNotIn("wifi", captured[0])

    def test_cli_help_works_without_pyserial(self):
        res = subprocess.run(
            [sys.executable, os.path.join(deploy_pet.REPO_DIR, "tools", "deploy_pet.py"), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0)
        self.assertIn("--clean-legacy", res.stdout)
        self.assertIn("--write-wifi", res.stdout)
        self.assertIn("--no-reset", res.stdout)

    def test_main_closes_board_when_connect_raises(self):
        closed = []

        class _FailingBoard:
            def __init__(self, port):
                self.port = port

            def connect(self):
                raise RuntimeError("prompt timeout")

            def close(self):
                closed.append(True)

        with mock.patch.object(deploy_pet, "RawPasteBoard", _FailingBoard), mock.patch.object(
            sys, "argv", ["deploy_pet.py", "--port", "/dev/null"]
        ):
            with self.assertRaises(RuntimeError):
                deploy_pet.main()
        self.assertEqual(closed, [True])

    def test_connect_phase1_succeeds_without_toggling_dtr_or_rts(self):
        class _TrackingSerial(_FakeSerial):
            def __init__(self, script_handler):
                super().__init__(script_handler)
                self.pin_writes = []

            def __setattr__(self, name, value):
                if name in ("dtr", "rts") and hasattr(self, "pin_writes"):
                    self.pin_writes.append((name, value))
                super().__setattr__(name, value)

        def handler(ser, data):
            if data == b"\x03":
                ser.rx.extend(b"\r\n>>> ")
            elif data == b"\x01":
                ser.rx.extend(b"raw REPL; CTRL-B to exit\r\n>")

        fake_ser = _TrackingSerial(handler)
        fake_serial_mod = type("_SerialMod", (), {"Serial": staticmethod(lambda *a, **kw: fake_ser)})
        board = deploy_pet.RawPasteBoard("/dev/cu.usbmodem1101")
        with mock.patch.object(deploy_pet, "serial", fake_serial_mod), mock.patch.object(
            deploy_pet.time, "sleep", return_value=None
        ):
            board.connect()

        self.assertTrue(board.raw)
        self.assertEqual(fake_ser.pin_writes, [])
        self.assertIn(b"\x03", fake_ser.tx)
        self.assertIn(b"\x01", fake_ser.tx)


if __name__ == "__main__":
    unittest.main()
