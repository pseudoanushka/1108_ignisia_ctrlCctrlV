@echo off
setlocal
cd /d "%~dp0"
if not defined QNX_TARGET exit /b 1
if "%~1"=="" exit /b 1
if not exist "%~1\trees.inc" exit /b 1
if not exist build mkdir build
set FLAGS=-Vgcc_ntox86_64 -std=c99 -O2 -Wall -Wextra -Werror
qcc %FLAGS% -DRISK_LIGHTGBM -I"%~1" -c risk.c -o build/monitor_risk.o || exit /b 1
qcc %FLAGS% -c monitor.c -o build/monitor.o || exit /b 1
ntox86_64-ar rcs build/libmonitor.a build/monitor_risk.o build/monitor.o || exit /b 1
qcc %FLAGS% replay_monitor.c build/libmonitor.a -lm -o build/replay_monitor || exit /b 1
qcc %FLAGS% test_monitor.c build/libmonitor.a -lm -o build/test_monitor || exit /b 1
