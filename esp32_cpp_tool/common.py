"""
common.py — Shared helpers for build.py and flash.py
"""

import glob
import os
import platform
import sys
from pathlib import Path

import yaml

IS_WINDOWS = platform.system() == "Windows"

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

def load_config(config_path: str, secrets_path: str) -> dict:
    """Load and deep-merge config.yaml with secrets.yaml (secrets win)."""
    def _load(path):
        p = Path(path)
        if not p.exists():
            return {}
        with open(p) as f:
            return yaml.safe_load(f) or {}

    def _merge(base: dict, override: dict) -> dict:
        result = base.copy()
        for key, val in override.items():
            if isinstance(val, dict) and isinstance(result.get(key), dict):
                result[key] = _merge(result[key], val)
            else:
                result[key] = val
        return result

    merged = _merge(_load(config_path), _load(secrets_path))
    if not merged:
        raise FileNotFoundError(
            f"No config found at '{config_path}'. "
            "Create one from config.yaml.example or check the path."
        )
    return merged


def cfg_get(cfg: dict, *keys, default=None):
    """Safe nested key access: cfg_get(cfg, 'aws', 'region')."""
    node = cfg
    for k in keys:
        if not isinstance(node, dict):
            return default
        node = node.get(k, default)
        if node is default:
            return default
    return node

# ---------------------------------------------------------------------------
# IDF / tool discovery
# ---------------------------------------------------------------------------

def setup_idf_environment(cfg: dict):
    """Source the ESP-IDF export script on macOS/Linux."""
    if IS_WINDOWS:
        return

    idf_path = os.path.expanduser(cfg_get(cfg, "idf", "version_path", default="~/esp/esp-idf"))
    export_script = os.path.join(idf_path, "export.sh")

    if not os.path.exists(export_script):
        print(f"Warning: ESP-IDF export.sh not found at {export_script}")
    else:
        try:
            import subprocess
            result = subprocess.run(
                ["bash", "-c", f"source {export_script} && env"],
                capture_output=True, text=True, timeout=30
            )
            if result.returncode == 0:
                for line in result.stdout.splitlines():
                    if "=" in line:
                        key, value = line.split("=", 1)
                        os.environ[key] = value
                print("ESP-IDF environment loaded from export.sh")
                return
            print(f"Warning: Failed to source export.sh: {result.stderr}")
        except Exception as e:
            print(f"Warning: Could not load ESP-IDF environment: {e}")

    if "IDF_PATH" not in os.environ:
        os.environ["IDF_PATH"] = idf_path
        print(f"Set IDF_PATH to {idf_path}")


def find_idf_python_and_idf_root(cfg: dict):
    """Locate the ESP-IDF Python interpreter and root directory."""
    espressif_dir = os.path.expanduser("~/.espressif")
    bin_dir    = "Scripts" if IS_WINDOWS else "bin"
    python_bin = "python.exe" if IS_WINDOWS else "python"

    py_envs = glob.glob(os.path.join(espressif_dir, "python_env", "idf*py*env"))
    py_envs = [p for p in py_envs if os.path.isfile(os.path.join(p, bin_dir, python_bin))]
    idf_python = os.path.join(py_envs[0], bin_dir, python_bin) if py_envs else sys.executable

    if not py_envs:
        print("ESP-IDF Python environment not found, falling back to system Python")

    configured = os.path.expanduser(cfg_get(cfg, "idf", "version_path", default=""))
    if configured and os.path.exists(configured):
        return idf_python, configured

    if IS_WINDOWS:
        import getpass
        esp_root = os.path.join("C:\\Users", getpass.getuser(), "esp")
    else:
        esp_root = os.path.expanduser("~/esp")

    candidates = (
        glob.glob(os.path.join(esp_root, "v*", "esp-idf")) +
        glob.glob(os.path.join(esp_root, "v*.*.*", "esp-idf"))
    )
    direct = os.path.join(esp_root, "esp-idf")
    if os.path.exists(direct):
        candidates.insert(0, direct)

    candidates = [p for p in candidates if os.path.exists(p)]
    if not candidates:
        raise FileNotFoundError(
            f"ESP-IDF not found under {esp_root}. "
            "Set idf.version_path in config.yaml or check your installation."
        )

    idf_root = candidates[0]
    print(f"Found ESP-IDF at: {idf_root}")
    return idf_python, idf_root


def find_latest_tool_bin_path(tool_name: str) -> str | None:
    espressif_dir = os.path.expanduser(f"~/.espressif/tools/{tool_name}")
    if not os.path.exists(espressif_dir):
        return None

    versions = sorted(
        [v for v in glob.glob(os.path.join(espressif_dir, "*")) if os.path.isdir(v)],
        reverse=True
    )
    if not versions:
        return None

    if tool_name == "cmake":
        mac_bin = os.path.join(versions[0], "CMake.app", "Contents", "bin")
        if os.path.exists(mac_bin):
            return mac_bin
        return os.path.join(versions[0], "bin")

    return versions[0]


def find_xtensa_bin_path(chip: str) -> str | None:
    base = os.path.expanduser("~/.espressif/tools")
    for name in (f"xtensa-esp-elf", f"xtensa-{chip}-elf"):
        tool_dir = os.path.join(base, name)
        if not os.path.exists(tool_dir):
            continue
        versions = sorted(
            [v for v in glob.glob(os.path.join(tool_dir, "*")) if os.path.isdir(v)],
            reverse=True
        )
        if not versions:
            continue
        for subpath in (os.path.join(versions[0], "xtensa-esp-elf", "bin"),
                        os.path.join(versions[0], "bin")):
            if os.path.exists(subpath):
                return subpath
    return None


def setup_idf_path_env(cfg: dict, idf_python: str, idf_root: str):
    """Populate PATH and IDF env vars needed to invoke idf.py and esptool."""
    chip = cfg_get(cfg, "device", "chip", default="esp32")
    idf_tools_path = os.path.join(idf_root, "tools")

    path_parts = []
    xtensa = find_xtensa_bin_path(chip)
    if xtensa:
        path_parts.append(xtensa)
    for tool in ("ninja", "cmake"):
        p = find_latest_tool_bin_path(tool)
        if p:
            path_parts.append(p)
    path_parts += [idf_tools_path, os.environ.get("PATH", "")]

    os.environ["PATH"]     = os.pathsep.join(path_parts)
    os.environ["IDF_PATH"] = idf_root

    if IS_WINDOWS:
        elfs_date = cfg_get(cfg, "idf", "esp_rom_elfs_date", default="20241011")
        os.environ["ESP_ROM_ELF_DIR"] = os.path.join(
            os.path.expanduser("~\\.espressif"), "tools", "esp-rom-elfs", elfs_date
        )
        os.environ["IDF_PYTHON_ENV_PATH"] = str(Path(idf_python).parent.parent)
