@echo off
setlocal
cd /d "%~dp0.."
if not defined QNX_TARGET exit /b 1
if "%~1"=="" exit /b 1
if not exist ".local_data\qnx8-vm" mkdir ".local_data\qnx8-vm"
call embedded\build-monitor.cmd "%~f1" || exit /b 1
cd /d "%~dp0.."
for %%f in (test_monitor replay_monitor bench_monitor) do (
    copy /y "embedded\build\%%f" ".local_data\qnx8-vm\%%f" >nul || exit /b 1
)
copy /y "embedded\monitor.build" ".local_data\qnx8-vm\monitor.build" >nul || exit /b 1
copy /y ".local_data\monitor_synthetic.txt" ".local_data\qnx8-vm\monitor_synthetic.txt" >nul || exit /b 1
cd .local_data\qnx8-vm
mkifs monitor.build monitor.ifs || exit /b 1
