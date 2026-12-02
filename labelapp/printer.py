"""Send rendered labels to a PT-E550W using the `ptouch` library's raster encoder.

Connections:
  * "192.168.1.50" or "192.168.1.50:9100"  -> raw TCP (Wi-Fi), works on any OS
  * "usb"                                   -> USB via pyusb/libusb (pip install "ptouch[usb]")
  * dry_run=True                            -> nothing is sent; the exact bytes are returned
"""

from __future__ import annotations

import socket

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


def print_labels(images: list[Image.Image], s: Settings, target: str = "", dry_run: bool = False) -> bytes:
    """Print images as one job. Returns the bytes sent (or that would be sent).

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
    for i, img in enumerate(images):
        last = i == len(images) - 1
        along = img.info.get("dpi_along", 180)
        label = ptouch.Label(img.convert("RGB"), tape_cls)
        raster = printer._generate_raster(printer._prepare_image(label.image, cfg), cfg)
        lines = img.width  # raster lines, already at the along-tape resolution
        auto_cut, half_cut = (True, False) if s.cut == "full" else (False, True)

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
