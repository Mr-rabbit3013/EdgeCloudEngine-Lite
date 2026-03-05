#!/bin/bash
# -*- coding:utf-8 -*-
# 打包脚本 - Linux/Mac平台
# 使用PyArmor对Python文件进行加密处理

# 获取脚本所在目录
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR" || exit 1

# 执行Python打包脚本
python3 build_package.py "$@"

