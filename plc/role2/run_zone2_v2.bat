@echo off
cd /d "%~dp0"

set "CSC=C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe"
if not exist "%CSC%" set "CSC=C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if not exist "%CSC%" (
    echo [ERROR] csc.exe not found.
    pause
    exit /b 1
)

echo [1/2] Compiling Zone2BridgeV2.cs (x86 for ActUtlType)...
"%CSC%" /nologo /codepage:65001 /platform:x86 /out:Zone2BridgeV2.exe Zone2BridgeV2.cs
if errorlevel 1 (
    echo [COMPILE FAILED] Check error message above.
    pause
    exit /b 1
)

echo [2/2] Starting Zone2BridgeV2.exe (x86)...
chcp 65001 > nul
Zone2BridgeV2.exe
pause
