"""The status check before printing, against a fake printer on a local port."""

import socket
import sys
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from labelapp import printer as PR  # noqa: E402
from labelapp.app import app  # noqa: E402

CABLE = {"label": "SW1.HDMIOUT2-MONITOR.HDMI"}


def frame(width=18, err1=0, err2=0, media=0x01):
    """A status reply as the printer sends it: Brother code 'B', series '0'."""
    b = bytearray(32)
    b[0:4] = bytes([0x80, 0x20, 0x42, 0x30])
    b[4], b[8], b[9], b[10], b[11] = 0x68, err1, err2, width, media
    return bytes(b)


class FakePrinter:
    """Listens like the printer's port 9100. `reply` is sent back for a status request
    (None = stay silent); everything else received is kept as the print job."""

    def __init__(self, reply):
        self.reply, self.jobs = reply, []
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen()
        self.target = f"127.0.0.1:{self.sock.getsockname()[1]}"
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                data = b""
                conn.settimeout(0.5)
                while True:
                    try:
                        chunk = conn.recv(65536)
                    except socket.timeout:
                        chunk = b""
                    if not chunk:
                        break
                    data += chunk
                    if data.endswith(b"\x1biS"):
                        if self.reply is not None:
                            conn.sendall(self.reply)
                        data = b""
                if data:
                    self.jobs.append(data)

    def close(self):
        self.sock.close()


@pytest.fixture(autouse=True)
def quick_timeout(monkeypatch):
    monkeypatch.setattr(PR, "STATUS_TIMEOUT", 0.6)


@pytest.fixture
def api():
    return TestClient(app, base_url="http://localhost")


def run(api, reply, **extra):
    fake = FakePrinter(reply)
    try:
        r = api.post("/api/print", json={"cables": [CABLE], "target": fake.target, **extra})
        return r, fake
    finally:
        fake.close()


def test_ready_printer_gets_the_job(api):
    r, fake = run(api, frame())
    assert r.status_code == 200, r.text
    assert "ready with 18 mm laminated tape" in r.json()["printer_note"]
    assert fake.jobs and b"\x1biz" in fake.jobs[0]


@pytest.mark.parametrize("reply, words, reason", [
    (frame(err2=0x10), "cover is open", "printer"),
    (frame(width=0, err1=0x01), "no tape", "printer"),
    (frame(err1=0x02), "run out", "printer"),
    (frame(width=12), "12 mm tape", "tape_width"),
    (b"HTTP/1.1 400 Bad Request\r\n\r\n" + b" " * 8, "isn't a Brother P-touch", "not_brother"),
])
def test_problems_stop_the_job(api, reply, words, reason):
    r, fake = run(api, reply)
    detail = r.json()["detail"]
    assert r.status_code == 409 and words in detail["message"], r.text
    assert detail["reason"] == reason
    assert not fake.jobs


def test_silent_printer_still_prints(api):
    r, fake = run(api, None)
    assert r.status_code == 200, r.text
    assert "didn't report its status" in r.json()["printer_note"]
    assert fake.jobs


def test_check_can_be_skipped(api):
    r, fake = run(api, frame(width=12), check_printer=False)
    assert r.status_code == 200 and fake.jobs


def test_weak_battery_is_only_a_warning(api):
    r, _ = run(api, frame(err1=0x08))
    assert r.status_code == 200 and "batteries are weak" in r.json()["printer_note"]


def test_test_button_reports_status(api):
    fake = FakePrinter(frame(width=18))
    try:
        j = api.post("/api/check", json={"target": fake.target}).json()
    finally:
        fake.close()
    assert j["ok"] and j["status"]["width_mm"] == 18 and j["status"]["media"] == "laminated"
    fake = FakePrinter(frame(err2=0x10))
    try:
        j = api.post("/api/check", json={"target": fake.target}).json()
    finally:
        fake.close()
    assert not j["ok"] and "cover is open" in j["message"]
