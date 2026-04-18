"""
build.py — Cross-platform Rust ESP32 build script
Uses embuild to auto-download and manage ESP-IDF (no manual IDF install required)

Usage: python build.py [--release | -r]
"""

import argparse
import glob
import os
import shutil
import subprocess
import sys
from pathlib import Path

# ------------------------------------------------------------------------------
# Configuration — edit these for your project
# ------------------------------------------------------------------------------
TARGET           = "xtensa-esp32s3-espidf"
ESP_IDF_VERSION  = "v5.4.1"
FLASH_SIZE       = "16MB"
FLASH_MODE       = "dio"
FLASH_FREQ       = "80m"

SCRIPT_DIR   = Path(__file__).parent
FIRMWARE_DIR = SCRIPT_DIR / "firmware"

# ------------------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------------------

def run(cmd: list, **kwargs):
    """Run a command, raise on failure."""
    result = subprocess.run(cmd, **kwargs)
    if result.returncode != 0:
        raise RuntimeError(f"Command failed: {' '.join(str(c) for c in cmd)}")


def clean_env() -> dict:
    """
    Return a sanitized environment that won't conflict with embuild's
    managed Python/ESP-IDF toolchain.
    """
    env = os.environ.copy()

    # Strip vars that confuse embuild's sandboxed Python
    for var in ("IDF_PATH", "IDF_TOOLS_PATH", "VIRTUAL_ENV", "PYTHONHOME",
                "VIRTUAL_ENV_PROMPT", "_OLD_VIRTUAL_PATH", "PYTHONPATH"):
        env.pop(var, None)

    # Remove virtualenv paths from PATH
    path_parts = env.get("PATH", "").split(os.pathsep)
    path_parts = [p for p in path_parts if "/venv/bin" not in p and "/.venv/bin" not in p]
    env["PATH"] = os.pathsep.join(path_parts)

    # Tell esp-idf-sys which version to download
    env["ESP_IDF_VERSION"] = ESP_IDF_VERSION

    # Windows: use a short path to avoid 260-char limit
    if sys.platform == "win32":
        cargo_target = Path("C:/build/esp")
        cargo_target.mkdir(parents=True, exist_ok=True)
        env["CARGO_TARGET_DIR"] = str(cargo_target)

    return env


def find_embuild_dir() -> Path:
    """Locate the .embuild directory created by esp-idf-sys."""
    embuild = FIRMWARE_DIR / ".embuild" / "espressif"
    if not embuild.exists():
        raise FileNotFoundError(
            f".embuild not found at {embuild}\n"
            "Run the build once first so embuild can download ESP-IDF."
        )
    return embuild


def find_esp_idf_path(embuild_dir: Path) -> Path:
    """Find the latest downloaded ESP-IDF version in the embuild sandbox."""
    idf_base = embuild_dir / "esp-idf"
    versions = sorted(idf_base.iterdir(), key=lambda p: p.name) if idf_base.exists() else []
    versions = [v for v in versions if v.is_dir()]
    if not versions:
        raise FileNotFoundError(f"No ESP-IDF version found in {idf_base}")
    return versions[-1]  # latest


def find_esptool(embuild_dir: Path):
    """Find esptool in the embuild Python env, falling back to system PATH."""
    pattern = str(embuild_dir / "python_env" / "**" / "esptool*")
    matches = [Path(p) for p in glob.glob(pattern, recursive=True)
               if Path(p).is_file() and (not p.endswith(".py") or p.endswith("esptool.py"))]
    if matches:
        return matches[0]
    return shutil.which("esptool") or shutil.which("esptool.py")


# ------------------------------------------------------------------------------
# Steps
# ------------------------------------------------------------------------------

def ensure_esp_idf(env: dict):
    """Trigger an initial cargo build to let embuild fetch ESP-IDF if not present."""
    idf_base = FIRMWARE_DIR / ".embuild" / "espressif" / "esp-idf"
    if not idf_base.exists() or not any(idf_base.iterdir()):
        print(f"ESP-IDF not found locally. Downloading {ESP_IDF_VERSION} via cargo...")
        run(["cargo", "build", "-p", "esp-idf-sys"], cwd=FIRMWARE_DIR, env=env)


def build(release: bool, env: dict):
    cmd = ["cargo", "+esp", "build", "--target", TARGET]
    if release:
        cmd.append("--release")
    run(cmd, cwd=FIRMWARE_DIR, env=env)


def copy_artifacts(release: bool):
    build_type  = "release" if release else "debug"
    embuild_dir = find_embuild_dir()
    idf_path    = find_esp_idf_path(embuild_dir)

    cargo_target = Path(os.environ.get("CARGO_TARGET_DIR", FIRMWARE_DIR / "target"))
    target_dir   = cargo_target / TARGET / build_type
    bin_dir      = SCRIPT_DIR / "firmware" / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)

    # Bootloader
    bootloader_matches = list((target_dir / "build").rglob("bootloader.bin"))
    if bootloader_matches:
        shutil.copy2(bootloader_matches[0], bin_dir / "bootloader.bin")
        print("[OK] Copied bootloader.bin")
    else:
        print("WARNING: bootloader.bin not found in build output")

    # Partition table
    partitions_csv = FIRMWARE_DIR / "partitions.csv"
    if not partitions_csv.exists():
        raise FileNotFoundError(f"partitions.csv not found at {partitions_csv}")

    parttool = idf_path / "components" / "partition_table" / "gen_esp32part.py"
    run([sys.executable, str(parttool), "--flash-size", FLASH_SIZE,
         str(partitions_csv), str(bin_dir / "partition-table.bin")])
    print("[OK] Generated partition-table.bin")

    # ELF -> flashable .bin
    elf = target_dir / "firmware"
    if not elf.exists():
        raise FileNotFoundError(f"Firmware ELF not found at {elf}")

    esptool = find_esptool(embuild_dir)
    if esptool:
        run([str(esptool), "--chip", "esp32s3", "elf2image",
             "--flash_mode", FLASH_MODE,
             "--flash_freq", FLASH_FREQ,
             "--flash_size", FLASH_SIZE,
             "-o", str(bin_dir / "firmware.bin"),
             str(elf)])
        print("[OK] Generated firmware.bin")
    else:
        shutil.copy2(elf, bin_dir / "firmware.elf")
        print("WARNING: esptool not found — copied firmware.elf (flash manually with idf.py flash)")

    print(f"\n[OK] Build complete. Artifacts in {bin_dir}")
    for f in sorted(bin_dir.iterdir()):
        print(f"  {f.name}  ({f.stat().st_size // 1024} KB)")


# ------------------------------------------------------------------------------
# Main
# ------------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Rust ESP32 build script")
    parser.add_argument("--release", "-r", action="store_true", help="Build in release mode")
    args = parser.parse_args()

    build_type = "release" if args.release else "debug"
    print(f"==== Rust ESP32 Build Script [{build_type}] ====\n")

    env = clean_env()

    # Source cargo env on Unix if needed
    if sys.platform != "win32":
        cargo_env = Path.home() / ".cargo" / "env"
        if cargo_env.exists():
            result = subprocess.run(
                ["bash", "-c", f"source {cargo_env} && env"],
                capture_output=True, text=True
            )
            for line in result.stdout.splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    env.setdefault(k, v)

    print(f"Target ESP-IDF version: {ESP_IDF_VERSION}")

    ensure_esp_idf(env)
    build(args.release, env)
    copy_artifacts(args.release)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"\nERROR: {e}")
        sys.exit(1)