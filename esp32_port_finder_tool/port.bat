@echo off
setlocal enabledelayedexpansion

echo ==== Detecting ESP32-S3 Port ====

set "ESP32_PORT="

for /f "tokens=2 delims==" %%a in ('wmic path Win32_PnPEntity where "Name like '%%COM%%'" get Name /value 2^>nul') do (
    set "device_name=%%a"
    echo !device_name! | findstr /i "CH343" >nul
    if !errorlevel! equ 0 (
        for /f "tokens=2 delims=()" %%c in ("!device_name!") do (
            set "ESP32_PORT=%%c"
            goto :found
        )
    )
)

:found
if defined ESP32_PORT (
    echo Found ESP32-S3 on port: %ESP32_PORT%
) else (
    echo ESP32-S3 port not found
)