"""
build.py — ESP32 build script (C/C++ via idf.py)
Supports: Windows, macOS, Linux

Usage:
    python build.py                  # uses config.yaml + secrets.yaml
    python build.py --config my.yaml # use a custom config file
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

from common import (
    IS_WINDOWS,
    cfg_get,
    find_idf_python_and_idf_root,
    load_config,
    setup_idf_environment,
    setup_idf_path_env,
)

# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------

def prepare_sdkconfig(project_dir: str, cfg: dict):
    partitions_src = cfg_get(cfg, "partitions_csv", default="partitions.csv")
    if os.path.exists(partitions_src):
        shutil.copyfile(partitions_src, os.path.join(project_dir, partitions_src))
    else:
        print(f"Warning: {partitions_src} not found — using default partition table")

    flash_size  = cfg_get(cfg, "flash", "flash_size", default="4MB").replace("MB", "")
    extra_lines = cfg_get(cfg, "sdkconfig_extras", default=[]) or []

    with open(os.path.join(project_dir, "sdkconfig.defaults"), "w") as f:
        f.writelines([
            "CONFIG_PARTITION_TABLE_CUSTOM=y\n",
            f'CONFIG_PARTITION_TABLE_CUSTOM_FILENAME="{partitions_src}"\n',
            "CONFIG_LWIP_PPP_SUPPORT=y\n",
            "CONFIG_LWIP_PPP_PAP_SUPPORT=y\n",
            "CONFIG_LWIP_PPP_CHAP_SUPPORT=y\n",
            "CONFIG_LWIP_PPP_MPPE_SUPPORT=y\n",
            f"CONFIG_ESPTOOLPY_FLASHSIZE_{flash_size}MB=y\n",
        ])
        for line in extra_lines:
            f.write(f"{line}\n")


def build_project(idf_python: str, idf_py_path: str, chip: str) -> bool:
    if not os.path.exists(idf_py_path):
        print(f"Error: idf.py not found at {idf_py_path}")
        return False
    try:
        print(f"Setting target to {chip}...")
        subprocess.run([idf_python, idf_py_path, "set-target", chip], check=True)
        print("Building (this may take several minutes)...")
        result = subprocess.run([idf_python, idf_py_path, "build"])
        if result.returncode == 0:
            print("Build successful!")
            return True
        print(f"Build failed (exit code {result.returncode})")
        return False
    except Exception as e:
        print(f"Build error: {e}")
        return False

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def parse_args():
    p = argparse.ArgumentParser(description="ESP32 build script")
    p.add_argument("--config",  default="config.yaml", help="Path to config file")
    p.add_argument("--secrets", default="secrets.yaml", help="Path to secrets file")
    return p.parse_args()


def main():
    args  = parse_args()
    cfg   = load_config(args.config, args.secrets)
    chip  = cfg_get(cfg, "device", "chip", default="esp32")

    print(f"=== {cfg_get(cfg, 'project', 'name', default='ESP32')} Build ===\n")

    setup_idf_environment(cfg)
    idf_python, idf_root = find_idf_python_and_idf_root(cfg)
    setup_idf_path_env(cfg, idf_python, idf_root)

    idf_py_path = os.path.join(idf_root, "tools", "idf.py")

    prepare_sdkconfig(os.getcwd(), cfg)

    if not build_project(idf_python, idf_py_path, chip):
        print("Build failed. Aborting.")
        sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        import traceback
        print(f"\nFatal error: {e}")
        traceback.print_exc()
        sys.exit(1)
