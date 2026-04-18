"""
flash.py — Cross-platform Rust ESP32 flash script
Supports: Windows, macOS, Linux

Usage:
    python flash.py              # auto-detect port
    python flash.py --port COM3  # specify port manually
    python flash.py --port /dev/ttyUSB0
"""

import argparse
import glob
import shutil
import subprocess
import sys
from pathlib import Path

# ------------------------------------------------------------------------------
# Configuration — edit these for your project
# ------------------------------------------------------------------------------
TARGET     = "xtensa-esp32s3-espidf"
CHIP       = "esp32s3"
BAUD       = 460800
FLASH_SIZE = "16MB"
FLASH_MODE = "dio"
FLASH_FREQ = "80m"

FLASH_OFFSETS = {
    "bootloader":      "0x0",
    "partition-table": "0x8000",
    "firmware":        "0x10000",
}

SCRIPT_DIR   = Path(__file__).parent
FIRMWARE_DIR = SCRIPT_DIR / "firmware"
BIN_DIR      = FIRMWARE_DIR / "bin"

# ------------------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------------------

def find_esptool() -> str:
    """Find esptool in the embuild Python env, falling back to system PATH."""
    embuild_dir = FIRMWARE_DIR / ".embuild" / "espressif"
    if embuild_dir.exists():
        matches = [
            Path(p) for p in glob.glob(str(embuild_dir / "python_env" / "**" / "esptool*"), recursive=True)
            if Path(p).is_file() and (not p.endswith(".py") or p.endswith("esptool.py"))
        ]
        if matches:
            return str(matches[0])

    esptool = shutil.which("esptool") or shutil.which("esptool.py")
    if esptool:
        return esptool

    raise FileNotFoundError(
        "esptool not found. Install it with: pip install esptool"
    )


def detect_port() -> str:
    """Auto-detect the ESP32 serial port."""
    try:
        import serial.tools.list_ports
    except ImportError:
        raise ImportError("pyserial not installed. Run: pip install pyserial")

    KNOWN_CHIPS = {"CH343", "CH342", "CH340", "CP210", "FTDI", "CP2102", "CP2104"}

    for port in serial.tools.list_ports.comports():
        if any(chip in port.description.upper() for chip in KNOWN_CHIPS):
            return port.device
        if sys.platform != "win32" and (
            "usbserial" in port.device or "usbmodem" in port.device
        ):
            return port.device

    # Fallback: any USB serial device
    usb_ports = [
        p.device for p in serial.tools.list_ports.comports()
        if "usb" in p.device.lower()
    ]
    if usb_ports:
        print(f"Auto-selected first USB serial port from: {usb_ports}")
        return usb_ports[0]

    raise RuntimeError(
        "No ESP32 device detected. Connect the device or specify --port manually."
    )


def verify_artifacts():
    """Check all required binaries exist before attempting to flash."""
    missing = [
        name for name in ("bootloader.bin", "partition-table.bin", "firmware.bin")
        if not (BIN_DIR / name).exists()
    ]
    if missing:
        raise FileNotFoundError(
            f"Missing firmware artifacts in {BIN_DIR}: {', '.join(missing)}\n"
            "Run build.py first."
        )

# ------------------------------------------------------------------------------
# Flash
# ------------------------------------------------------------------------------

def flash(port: str, esptool: str):
    cmd = [
        esptool,
        "--chip",   CHIP,
        "--port",   port,
        "--baud",   str(BAUD),
        "--before", "default_reset",
        "--after",  "hard_reset",
        "write_flash",
        "--flash_size", FLASH_SIZE,
        FLASH_OFFSETS["bootloader"],      str(BIN_DIR / "bootloader.bin"),
        FLASH_OFFSETS["partition-table"], str(BIN_DIR / "partition-table.bin"),
        FLASH_OFFSETS["firmware"],        str(BIN_DIR / "firmware.bin"),
    ]
    print("Flashing:", " ".join(cmd))
    subprocess.run(cmd, check=True)

# ------------------------------------------------------------------------------
# Main
# ------------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Rust ESP32 flash script")
    parser.add_argument("--port", "-p", help="Serial port (e.g. COM3 or /dev/ttyUSB0)")
    args = parser.parse_args()

    print("==== Rust ESP32 Flash ====\n")

    verify_artifacts()

    port    = args.port or detect_port()
    esptool = find_esptool()

    print(f"Port:    {port}")
    print(f"esptool: {esptool}\n")

    flash(port, esptool)
    print("\n[OK] Flash complete!")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"\nERROR: {e}")
        sys.exit(1)
