@echo off
REM 通用 PowerShell 脚本运行器
REM 用法示例：
REM   run_ps.bat your_script.ps1 arg1 arg2 ...

if "%~1"=="" (
    echo 用法：%~nx0 your_script.ps1 [args...]
    exit /b 1
)

set "PS_SCRIPT=%~1"
shift

REM 使用临时放宽的 ExecutionPolicy 执行 PowerShell 脚本
powershell -NoProfile -ExecutionPolicy Bypass -File "%PS_SCRIPT%" %*

