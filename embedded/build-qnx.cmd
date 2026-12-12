@echo off
setlocal
cd /d "%~dp0"
if not defined QNX_TARGET (
  echo Initialize the QNX SDP 8 environment first.
  exit /b 1
)
if not exist build mkdir build
qcc -Vgcc_ntox86_64 -std=c99 -O2 -Wall -Wextra -c risk.c -o build/risk.o || exit /b 1
ntox86_64-ar rcs build/librisk.a build/risk.o || exit /b 1
qcc -Vgcc_ntox86_64 -std=c99 -O2 -Wall -Wextra check.c build/librisk.a -lm -o build/risk_check || exit /b 1
