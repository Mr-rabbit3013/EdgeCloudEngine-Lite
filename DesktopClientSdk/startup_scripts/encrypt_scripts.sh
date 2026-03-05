#!/bin/bash
# -*- coding:utf-8 -*-
# Time:3/31/25 AM10:05
# Author:秋田
# FileName:encrypt_scripts.sh
# SoftWare:PyCharm

echo "=========================================="
echo "开始使用 Pyarmor 加密启动脚本"
echo "=========================================="

# 添加 Python 用户 bin 目录到 PATH
export PATH="$HOME/Library/Python/3.9/bin:$PATH"
export PATH="$HOME/.local/bin:$PATH"

# 获取脚本所在目录
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR" || exit 1

# 检查 pyarmor 是否安装
if ! command -v pyarmor &> /dev/null; then
    echo "⚠️  未安装 Pyarmor，正在安装..."
    pip3 install pyarmor
    export PATH="$HOME/Library/Python/3.9/bin:$PATH"
    export PATH="$HOME/.local/bin:$PATH"
fi

echo "✓ 使用 PyArmor: $(which pyarmor)"
pyarmor --version | head -n 1

# 创建输出目录
rm -rf mac linux windows
mkdir -p mac linux windows

# 加密 start_linux.py
echo ""
echo "正在加密 start_linux.py..."
if [ -f "start_linux.py" ]; then
    rm -rf encrypted_temp
    mkdir -p encrypted_temp
    
    # 使用PyArmor加密
    pyarmor gen --output encrypted_temp start_linux.py 2>&1 | grep -v "INFO" || echo "    ⚠️  start_linux.py 加密跳过"
    
    # 复制加密后的文件到linux目录
    if [ -f "encrypted_temp/start_linux.py" ]; then
        cp encrypted_temp/start_linux.py linux/
        echo "  ✓ 已加密并复制到 linux/start_linux.py"
        
        # 复制PyArmor运行时
        if [ -d "encrypted_temp/pyarmor_runtime_000000" ]; then
            cp -r encrypted_temp/pyarmor_runtime_000000 linux/
            echo "  ✓ 已复制PyArmor运行时到 linux/"
        fi
        
        # 修复导入路径（如果需要）
        if grep -q "from pyarmor_runtime_" "linux/start_linux.py" 2>/dev/null; then
            # 对于独立脚本，保持绝对导入即可
            echo "  ✓ 导入路径检查完成"
        fi
    else
        echo "  ❌ 加密失败：未找到加密后的文件"
    fi
    
    rm -rf encrypted_temp
else
    echo "  ❌ 未找到 start_linux.py"
fi

# 加密 start_win.py
echo ""
echo "正在加密 start_win.py..."
if [ -f "start_win.py" ]; then
    rm -rf encrypted_temp
    mkdir -p encrypted_temp
    
    # 使用PyArmor加密
    pyarmor gen --output encrypted_temp start_win.py 2>&1 | grep -v "INFO" || echo "    ⚠️  start_win.py 加密跳过"
    
    # 复制加密后的文件到windows目录
    if [ -f "encrypted_temp/start_win.py" ]; then
        cp encrypted_temp/start_win.py windows/
        echo "  ✓ 已加密并复制到 windows/start_win.py"
        
        # 复制PyArmor运行时
        if [ -d "encrypted_temp/pyarmor_runtime_000000" ]; then
            cp -r encrypted_temp/pyarmor_runtime_000000 windows/
            echo "  ✓ 已复制PyArmor运行时到 windows/"
        fi
        
        # 修复导入路径（如果需要）
        if grep -q "from pyarmor_runtime_" "windows/start_win.py" 2>/dev/null; then
            # 对于独立脚本，保持绝对导入即可
            echo "  ✓ 导入路径检查完成"
        fi
    else
        echo "  ❌ 加密失败：未找到加密后的文件"
    fi
    
    rm -rf encrypted_temp
else
    echo "  ❌ 未找到 start_win.py"
fi

# Mac平台不需要加密，直接复制原始脚本（如果需要）
echo ""
echo "Mac平台使用原始脚本（不加密）"
# 如果需要，可以在这里复制start_mac.sh

echo ""
echo "=========================================="
echo "加密完成！"
echo "=========================================="
echo "输出目录："
echo "  - mac/     : Mac平台启动脚本"
echo "  - linux/   : Linux平台加密脚本和启动脚本"
echo "  - windows/ : Windows平台加密脚本和启动脚本"
echo ""

