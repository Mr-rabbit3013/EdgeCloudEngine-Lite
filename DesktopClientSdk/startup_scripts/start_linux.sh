#!/bin/bash
# -*- coding:utf-8 -*-
# Time:3/31/25 AM10:05
# Author:秋田
# FileName:start_linux.sh
# SoftWare:PyCharm
"""
Linux平台原生机器人启动脚本
使用Token认证模式，从命令行参数获取所有配置
初始化Chrome浏览器并打开官网
"""

# 获取脚本所在目录
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

# 切换到项目目录
cd "$PROJECT_DIR" || exit 1

# 执行Python启动脚本（包含浏览器初始化）
python "$SCRIPT_DIR/start_linux.py" "$@"

