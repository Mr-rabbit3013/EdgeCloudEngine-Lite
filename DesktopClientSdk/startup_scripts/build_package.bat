@echo off
REM -*- coding:utf-8 -*-
REM 打包脚本 - Windows平台
REM 使用PyArmor对Python文件进行加密处理

REM 获取脚本所在目录
set SCRIPT_DIR=%~dp0
cd /d "%SCRIPT_DIR%"

REM 执行Python打包脚本
python build_package.py %*

