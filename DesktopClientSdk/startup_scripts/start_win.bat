@echo off
REM -*- coding:utf-8 -*-
REM Time:3/31/25 AM10:05
REM Author:秋田
REM FileName:start_win.bat
REM SoftWare:PyCharm
REM Windows平台原生机器人启动脚本
REM 使用Token认证模式，从命令行参数获取所有配置
REM 初始化Chrome浏览器并打开官网

REM 获取脚本所在目录
set SCRIPT_DIR=%~dp0
set PROJECT_DIR=%SCRIPT_DIR%..

REM 切换到项目目录
cd /d "%PROJECT_DIR%"

REM 执行Python启动脚本（包含浏览器初始化）
python "%SCRIPT_DIR%start_win.py" %*

