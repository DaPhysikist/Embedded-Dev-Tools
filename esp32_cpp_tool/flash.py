"""
flash.py — ESP32 factory flash tool
Supports: Windows, macOS, Linux

Usage:
    python flash.py                  # uses config.yaml + secrets.yaml
    python flash.py --aws            # force-enable AWS
    python flash.py --no-aws         # force-disable AWS
    python flash.py --monitor        # open serial monitor after flashing
    python flash.py --config my.yaml # use a custom config file

Setup:
    1. Copy secrets.yaml.example → secrets.yaml and fill in values
    2. Edit config.yaml for your project
    3. Add secrets.yaml to .gitignore
"""

import argparse
import os
import platform
import random
import string
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import serial.tools.list_ports

from common import (
    IS_WINDOWS,
    cfg_get,
    find_idf_python_and_idf_root,
    load_config,
    setup_idf_environment,
    setup_idf_path_env,
)

# ---------------------------------------------------------------------------
# AWS
# ---------------------------------------------------------------------------

def authenticate_with_aws(cfg: dict):
    import boto3
    profile = cfg_get(cfg, "aws", "profile", default="default")
    region  = cfg_get(cfg, "aws", "region",  default=None)
    try:
        session  = boto3.Session(profile_name=profile, region_name=region)
        identity = session.client("sts").get_caller_identity()
        print(f"Authenticated with AWS as {identity['Arn']}")
        return session
    except Exception as e:
        raise RuntimeError(f"AWS authentication failed: {e}")


def get_serial_number_from_aws(session, cfg: dict) -> str:
    table    = cfg_get(cfg, "aws", "dynamodb_table", default="SerialNumbers")
    dynamodb = session.client("dynamodb")
    response = dynamodb.scan(TableName=table)

    if response.get("Items"):
        latest     = max(response["Items"], key=lambda x: x["Timestamp"]["S"])
        new_serial = str(int(latest["SerialNumber"]["N"]) + 1)
    else:
        new_serial = "1000"

    dynamodb.put_item(
        TableName=table,
        Item={
            "SerialNumber": {"N": new_serial},
            "Timestamp":    {"S": datetime.now().strftime("%Y-%m-%dT%H:%M:%S")},
        },
    )
    return new_serial


def upload_to_aws(session, secret_name: str, ssid: str, password: str):
    sm          = session.client("secretsmanager")
    secret_data = str({"SSID": ssid, "Password": password})
    try:
        sm.create_secret(Name=secret_name, SecretString=secret_data)
        print(f"Uploaded credentials → Secrets Manager: {secret_name}")
    except sm.exceptions.ResourceExistsException:
        sm.update_secret(SecretId=secret_name, SecretString=secret_data)
        print(f"Updated existing secret: {secret_name}")

# ---------------------------------------------------------------------------
# Credentials / NVS
# ---------------------------------------------------------------------------

def generate_ssid(project_name: str, serial: str | None) -> str:
    name = project_name.upper().replace(" ", "_")
    return f"{name}_{serial}" if serial else name


def generate_wifi_password(length: int = 16) -> str:
    return "".join(random.choices(string.ascii_letters + string.digits, k=length))


def generate_nvs_csv(cfg: dict, ssid: str, password: str, csv_path: str):
    namespace  = cfg_get(cfg, "nvs", "namespace",    default="WiFi")
    ssid_key   = cfg_get(cfg, "nvs", "ssid_key",     default="ssid")
    passwd_key = cfg_get(cfg, "nvs", "password_key", default="password")

    with open(csv_path, "w") as f:
        f.write("key,type,encoding,value\n")
        f.write(f"{namespace},namespace,,\n")
        f.write(f"{ssid_key},string,string,{ssid}\n")
        f.write(f"{passwd_key},string,string,{password}\n")


def generate_nvs_bin(csv_path: str, bin_path: str, partition_size: str):
    try:
        subprocess.run(
            [sys.executable, "-m", "esp_idf_nvs_partition_gen",
             "generate", csv_path, bin_path, partition_size],
            check=True
        )
        print("NVS binary generated via esp_idf_nvs_partition_gen")
    except (subprocess.CalledProcessError, FileNotFoundError):
        print("Warning: esp_idf_nvs_partition_gen unavailable — writing placeholder NVS binary")
        size = int(partition_size, 16) if partition_size.startswith("0x") else int(partition_size)
        with open(bin_path, "wb") as f:
            f.write(b"\x00" * size)
        print(f"Placeholder NVS binary written ({size} bytes). Use esp_idf_nvs_partition_gen in production.")

# ---------------------------------------------------------------------------
# Device
# ---------------------------------------------------------------------------

def detect_esp32_port(cfg: dict) -> str | None:
    known_chips = [c.upper() for c in cfg_get(cfg, "device", "usb_chips", default=[])]

    for port in serial.tools.list_ports.comports():
        if any(chip in port.description.upper() for chip in known_chips):
            return port.device
        if not IS_WINDOWS and ("usbserial" in port.device or "usbmodem" in port.device):
            return port.device

    usb_ports = [p.device for p in serial.tools.list_ports.comports()
                 if "usb" in p.device.lower()]
    if usb_ports:
        print(f"Auto-selected first USB serial port from: {usb_ports}")
        return usb_ports[0]

    return None

# ---------------------------------------------------------------------------
# Flash & monitor
# ---------------------------------------------------------------------------

def flash_device(cfg: dict, port: str, build_dir: str, nvs_bin_path: str):
    fw_bin     = cfg_get(cfg, "project", "firmware_bin", default="firmware.bin")
    chip       = cfg_get(cfg, "device",  "chip",         default="esp32")
    baud       = cfg_get(cfg, "device",  "baud",         default=460800)
    fl         = cfg_get(cfg, "flash",   default={})
    bl_offset  = fl.get("bootloader_offset",     "0x0")
    pt_offset  = fl.get("partition_table_offset", "0x8000")
    fw_offset  = fl.get("firmware_offset",        "0x10000")
    nvs_offset = cfg_get(cfg, "nvs", "partition_offset", default="0x9000")

    cmd = [
        sys.executable, "-m", "esptool",
        "--chip", chip, "--port", port, "--baud", str(baud),
        "write_flash",
        bl_offset,  os.path.join(build_dir, "bootloader", "bootloader.bin"),
        pt_offset,  os.path.join(build_dir, "partition_table", "partition-table.bin"),
        fw_offset,  os.path.join(build_dir, fw_bin),
        nvs_offset, nvs_bin_path,
    ]
    print("Flashing:", " ".join(cmd))
    subprocess.run(cmd, check=True)


def start_monitor(idf_python: str, idf_py_path: str, port: str):
    print(f"Starting monitor on {port} (Ctrl+] to exit)")
    subprocess.run([idf_python, idf_py_path, "monitor", "-p", port], check=True)

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def parse_args():
    p = argparse.ArgumentParser(description="ESP32 factory flash tool")
    p.add_argument("--config",  default="config.yaml",  help="Path to config file")
    p.add_argument("--secrets", default="secrets.yaml", help="Path to secrets file")
    p.add_argument("--aws",     action="store_true", default=None, help="Force-enable AWS")
    p.add_argument("--no-aws",  action="store_true",               help="Force-disable AWS")
    p.add_argument("--monitor", action="store_true",               help="Open serial monitor after flash")
    return p.parse_args()


def main():
    args = parse_args()
    cfg  = load_config(args.config, args.secrets)

    print(f"=== {cfg_get(cfg, 'project', 'name', default='ESP32')} Flash ({platform.system()}) ===\n")

    # AWS
    if args.no_aws:
        aws_enabled = False
    elif args.aws:
        aws_enabled = True
    else:
        aws_enabled = cfg_get(cfg, "aws", "enabled", default=False)

    aws_session = authenticate_with_aws(cfg) if aws_enabled else None

    # Serial number
    serial = get_serial_number_from_aws(aws_session, cfg) if aws_session else None
    if serial:
        print(f"Serial number: {serial}")

    # Credentials
    project_name  = cfg_get(cfg, "project", "name",          default="DEVICE")
    passwd_length = cfg_get(cfg, "nvs",     "password_length", default=16)
    ssid          = generate_ssid(project_name, serial)
    password      = generate_wifi_password(passwd_length)
    print(f"SSID: {ssid}   Password: {password}")

    nvs_csv  = "nvs_credentials.csv"
    nvs_bin  = "nvs_credentials.bin"
    nvs_size = cfg_get(cfg, "nvs", "partition_size", default="0x14000")
    generate_nvs_csv(cfg, ssid, password, nvs_csv)
    generate_nvs_bin(nvs_csv, nvs_bin, nvs_size)

    # Device
    port = detect_esp32_port(cfg)
    if not port:
        print("No ESP32 device detected. Connect the device and retry.")
        sys.exit(1)
    print(f"Device port: {port}")

    # IDF env (needed for monitor)
    setup_idf_environment(cfg)
    idf_python, idf_root = find_idf_python_and_idf_root(cfg)
    setup_idf_path_env(cfg, idf_python, idf_root)
    idf_py_path = os.path.join(idf_root, "tools", "idf.py")

    # Flash
    flash_device(cfg, port, os.path.join(os.getcwd(), "build"), nvs_bin)

    # Upload to AWS
    if aws_session:
        secret_prefix = cfg_get(cfg, "aws", "secrets_prefix", default="Credentials")
        upload_to_aws(aws_session, f"{project_name}{secret_prefix}_{serial}", ssid, password)

    print(f"\n✓ Flash complete!")
    print(f"  SSID:     {ssid}")
    print(f"  Password: {password}")

    if args.monitor or input("Start serial monitor? (y/n): ").strip().lower() in ("y", "yes"):
        start_monitor(idf_python, idf_py_path, port)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        import traceback
        print(f"\nFatal error: {e}")
        traceback.print_exc()
        sys.exit(1)
