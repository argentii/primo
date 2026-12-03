"""Send rendered labels to a PT-E550W using the `ptouch` library's raster encoder.

Connections:
  * "192.168.1.50" or "192.168.1.50:9100"  -> raw TCP (Wi-Fi), works on any OS
  * "usb"                                   -> USB via pyusb/libusb (pip install "ptouch[usb]")
  * dry_run=True                            -> nothing is sent; the exact bytes are returned
"""

from __future__ import annotations

import socket
import time
from dataclasses import dataclass, field

from PIL import Image
import ptouch
from ptouch.connection import Connection
from ptouch.printers import PTE550W

from .render import TAPES, Settings


class CaptureConnection(Connection):
    """Collects the bytes a print job would send, for dry runs and tests."""

    def __init__(self):
        self.data = bytearray()

    def connect(self, printer):
        pass

    def write(self, payload: bytes) -> None:
        self.data += payload

    def close(self) -> None:
        pass


def _connection(target: str) -> Connection:
    target = target.strip()
    if target.lower().startswith("usb"):
        return ptouch.ConnectionUSB(product_id=PTE550W.USB_PRODUCT_ID)
    host, _, port = target.partition(":")
    return ptouch.ConnectionNetwork(host, int(port or 9100), timeout=10.0)


# ---------- printer status ----------
# The printer answers "ESC i S" with a 32-byte status frame (Brother Raster Command Reference).
# Before the request: 100 NUL bytes ("invalidate") and ESC @ ("initialize"), as at the start of
# every job, so a half-received command can't swallow the request.
STATUS_REQUEST = b"\x00" * 100 + b"\x1b@" + b"\x1biS"
STATUS_LEN = 32

ERRORS_1 = {0x01: "There's no tape in the printer.", 0x02: "The tape has run out.",
            0x04: "The cutter is jammed.", 0x08: "The batteries are weak.",
            0x40: "The wrong power adapter is connected."}
ERRORS_2 = {0x01: "The tape is the wrong kind or isn't supported.", 0x02: "The printer's buffer is full.",
            0x04: "The printer reported a communication error.", 0x08: "The printer's buffer is full.",
            0x10: "The cover is open.", 0x20: "The printer is too hot; let it cool down.",
            0x80: "The printer reported a system error."}
WARN_ONLY = {"The batteries are weak."}
MEDIA_TYPES = {0x00: "no tape", 0x01: "laminated", 0x03: "non-laminated", 0x04: "fabric",
               0x11: "heat-shrink 2:1", 0x13: "flexible", 0x14: "flexible ID", 0x15: "satin",
               0x17: "heat-shrink 3:1", 0xFF: "incompatible"}


@dataclass
class PrinterStatus:
    model_code: int
    width_mm: int          # tape width the printer sees (0 = none)
    media: str
    errors: list[str] = field(default_factory=list)    # problems that stop printing
    warnings: list[str] = field(default_factory=list)  # worth knowing, not blocking

    def describe(self) -> str:
        tape = f"{self.width_mm} mm {self.media} tape" if self.width_mm else "no tape"
        problems = " ".join(self.errors + self.warnings)
        return f"Printer ready with {tape}." if not problems else f"{problems} (Tape: {tape}.)"


def parse_status(data: bytes) -> PrinterStatus:
    """Decode a 32-byte status frame. Raises ValueError if it isn't one from a Brother P-touch."""
    if len(data) < STATUS_LEN or data[0] != 0x80 or data[1] != 0x20 or data[2] != 0x42 or data[3] != 0x30:
        raise ValueError("not a Brother P-touch status reply")
    problems = [msg for bit, msg in ERRORS_1.items() if data[8] & bit]
    problems += [msg for bit, msg in ERRORS_2.items() if data[9] & bit and msg not in problems]
    return PrinterStatus(
        model_code=data[4], width_mm=data[10], media=MEDIA_TYPES.get(data[11], f"type 0x{data[11]:02x}"),
        errors=[p for p in problems if p not in WARN_ONLY], warnings=[p for p in problems if p in WARN_ONLY])


STATUS_TIMEOUT = 3.0  # seconds to wait for a status reply


def read_status(target: str, timeout: float | None = None) -> PrinterStatus | None:
    """Ask the printer for its status. Returns None if it doesn't answer in time (some printers
    don't reply to status requests over Wi-Fi). Raises ValueError if something answers that
    isn't a Brother P-touch, and OSError if nothing accepts the connection."""
    timeout = STATUS_TIMEOUT if timeout is None else timeout
    target = target.strip()
    if target.lower().startswith("usb"):
        return _read_status_usb()
    host, _, port = target.partition(":")
    with socket.create_connection((host, int(port or 9100)), timeout=timeout) as sock:
        sock.sendall(STATUS_REQUEST)
        data, deadline = b"", time.monotonic() + timeout
        while len(data) < STATUS_LEN and time.monotonic() < deadline:
            sock.settimeout(max(0.05, deadline - time.monotonic()))
            try:
                chunk = sock.recv(STATUS_LEN - len(data))
            except socket.timeout:
                break
            if not chunk:
                break
            data += chunk
    if not data:
        return None
    return parse_status(data)


def _read_status_usb() -> PrinterStatus | None:
    try:
        conn = ptouch.ConnectionUSB(product_id=PTE550W.USB_PRODUCT_ID)
        printer = PTE550W(CaptureConnection(), high_resolution=False)
        conn.connect(printer)
        try:
            conn.write(STATUS_REQUEST)
            data = b""
            for _ in range(20):
                data += conn.read(STATUS_LEN) or b""
                if len(data) >= STATUS_LEN:
                    break
                time.sleep(0.1)
        finally:
            conn.close()
    except Exception:
        return None
    return parse_status(data) if data else None


def preflight(target: str, tape_key: str | None) -> tuple[bool, str]:
    """Check the printer before sending a job: (go ahead?, message). See preflight_reason."""
    ok, msg, _ = preflight_reason(target, tape_key)
    return ok, msg


def preflight_reason(target: str, tape_key: str | None) -> tuple[bool, str, str]:
    """Check the printer before sending a job: (go ahead?, message, reason).

    Refuses when something answers that isn't a Brother P-touch ("not_brother"), when it can't
    be reached ("unreachable"), when the printer reports a problem such as no tape or the cover
    open ("printer"), or when its tape isn't the width the labels were drawn for ("tape_width").
    A printer that doesn't answer at all is printed to anyway, as before (reason "")."""
    try:
        st = read_status(target)
    except ValueError:
        return False, ("Something answered at this address, but it isn't a Brother P-touch printer. "
                       "Check the printer address."), "not_brother"
    except OSError as e:
        return False, f"Couldn't reach the printer: {e}", "unreachable"
    if st is None:
        return True, "The printer didn't report its status, so it couldn't be checked first.", ""
    if st.errors:
        return False, st.describe(), "printer"
    want = TAPES[tape_key][2] if tape_key and tape_key.startswith("tze") else None
    if want and st.width_mm and st.width_mm != round(want):
        return False, (f"The printer has {st.width_mm} mm tape, but these labels are for {TAPES[tape_key][0]}. "
                       "Swap the cassette or change the preset's tape."), "tape_width"
    return True, st.describe(), ""


def check_reachable(target: str, timeout: float = 3.0) -> tuple[bool, str]:
    """Open and close a TCP connection to the printer's raw-print port."""
    if target.lower().startswith("usb"):
        return True, "USB is checked when printing."
    host, _, port = target.strip().partition(":")
    try:
        with socket.create_connection((host, int(port or 9100)), timeout=timeout):
            return True, f"{host}:{port or 9100} accepted a connection."
    except OSError as e:
        return False, f"Couldn't reach {host}:{port or 9100}: {e}"


def print_labels(images: list[Image.Image], s: Settings, target: str = "", dry_run: bool = False,
                 groups: list[int] | None = None) -> bytes:
    """Print images as one job. Returns the bytes sent (or that would be sent).

    groups: how many images in a row belong together (one cable's labels). With cut "cable",
    labels in a group are half-cut apart and the tape is fully cut after each group. Without
    groups, the whole job is one group.

    Uses the ptouch library's commands and raster encoder, but builds each page itself so that
    high-resolution labels are sent as real 360 dpi lines. (The library's own high-res mode
    takes a 180 dpi image and sends every line twice, which gains nothing.)
    """
    if not images:
        raise ValueError("Nothing to print")
    tape_cls = TAPES[s.tape][1]

    capture = CaptureConnection()
    printer = PTE550W(capture, high_resolution=False)  # writes invalidate + initialize
    cfg = printer.get_tape_config(tape_cls())
    # labels followed by a full cut (the job's last label is always cut, by the final feed)
    ends, n = set(), 0
    for size in groups or [len(images)]:
        n += size
        ends.add(n - 1)
    for i, img in enumerate(images):
        last = i == len(images) - 1
        along = img.info.get("dpi_along", 180)
        label = ptouch.Label(img.convert("RGB"), tape_cls)
        raster = printer._generate_raster(printer._prepare_image(label.image, cfg), cfg)
        lines = img.width  # raster lines, already at the along-tape resolution
        # Cut settings are sent with every label, so each label can end in its own kind of cut,
        # the same way the ptouch library prints a run of labels.
        full = s.cut == "full" or (s.cut == "cable" and i in ends)
        auto_cut, half_cut = (True, False) if full else (False, True)

        page = printer._cmd_raster_mode() + printer._additional_control_commands()
        page += printer._cmd_print_information(lines, printer._get_media_type(label.tape), label.tape.width_mm)
        page += printer._cmd_mode_settings(auto_cut=auto_cut)
        if auto_cut and printer.SUPPORTS_PAGE_NUMBER_CUTS:
            page += printer._cmd_page_number_cuts(pages=1)
        page += printer._cmd_advanced_mode_settings(half_cut=half_cut, chain_printing=False,
                                                    high_resolution=along > 180)
        page += printer._cmd_margin(round(s.margin_mm * along / 25.4))  # margin is in raster lines
        page += printer._cmd_set_compression(tiff_compression=printer.use_compression)
        page += printer._build_raster_data(raster, lines, high_resolution=False)
        page += b"\x1a" if last else b"\x0c"  # print + feed/cut at the end, else just print
        capture.write(page)
    job = bytes(capture.data)

    if not dry_run:
        conn = _connection(target)
        conn.connect(printer)
        try:
            conn.write(job)
        finally:
            conn.close()
    return job
