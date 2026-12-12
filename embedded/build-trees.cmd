@echo off
setlocal
cd /d "%~dp0"
if not defined QNX_TARGET exit /b 1
if not exist build mkdir build
qcc -Vgcc_ntox86_64 -std=c99 -O2 -Wall -Wextra -DRISK_LIGHTGBM -c risk.c -o build/trees.o || exit /b 1
ntox86_64-ar rcs build/librisk_trees.a build/trees.o || exit /b 1
