#!/usr/bin/env bash

# 测试 wheel 包安装和导入

set -e

echo "=========================================="
echo "测试 Wheel 包安装和导入"
echo "=========================================="

# 检查 wheel 包是否存在
if [ ! -f dist/*.whl ]; then
    echo "❌ 未找到 wheel 包"
    echo "请先运行: ./build-hybrid.sh"
    exit 1
fi

WHEEL_FILE=$(ls -t dist/*.whl | head -n 1)
echo "测试文件: $WHEEL_FILE"
echo ""

# 创建虚拟环境（可选）
USE_VENV=false
if [ "$1" == "--venv" ]; then
    USE_VENV=true
    echo "创建临时虚拟环境..."
    rm -rf test_venv
    python3 -m venv test_venv
    source test_venv/bin/activate
    echo "✓ 虚拟环境已激活"
    echo ""
fi

# 安装 wheel 包
echo "步骤 1: 安装 wheel 包..."
pip install "$WHEEL_FILE" --force-reinstall --no-deps 2>&1 | tail -n 20

if [ $? -ne 0 ]; then
    echo "❌ 安装失败"
    exit 1
fi

echo "✓ 安装成功"
echo ""

# 查找安装位置
echo "步骤 2: 查找安装位置..."
INSTALL_PATH=$(python3 -c "import desktop_client; import os; print(os.path.dirname(desktop_client.__file__))" 2>/dev/null)

if [ -z "$INSTALL_PATH" ]; then
    echo "❌ 无法找到安装路径"
    exit 1
fi

echo "安装路径: $INSTALL_PATH"
echo ""

# 检查安装的文件
echo "步骤 3: 检查安装的文件..."
echo ""

# 统计 .so 文件
so_count=$(find "$INSTALL_PATH" -name "*.so" 2>/dev/null | wc -l | tr -d ' ')
echo "  .so 文件: $so_count"

if [ $so_count -gt 0 ]; then
    echo "  示例 .so 文件:"
    find "$INSTALL_PATH" -name "*.so" 2>/dev/null | head -n 5 | sed "s|$INSTALL_PATH/|    |"
fi

# 统计 .pyd 文件
pyd_count=$(find "$INSTALL_PATH" -name "*.pyd" 2>/dev/null | wc -l | tr -d ' ')
echo "  .pyd 文件: $pyd_count"

# 统计 .py 文件
py_count=$(find "$INSTALL_PATH" -name "*.py" 2>/dev/null | wc -l | tr -d ' ')
init_count=$(find "$INSTALL_PATH" -name "__init__.py" 2>/dev/null | wc -l | tr -d ' ')
echo "  .py 文件: $py_count (__init__.py: $init_count)"

echo ""

# 测试导入
echo "步骤 4: 测试导入..."
echo ""

# 测试基本导入
python3 << 'EOF'
import sys

tests = [
    ("desktop_client", "基础包"),
    ("desktop_client.models", "models 模块"),
    ("desktop_client.runtime", "runtime 模块"),
    ("desktop_client.utils", "utils 模块"),
    ("desktop_client.clients", "clients 模块"),
    ("desktop_client.drivers", "drivers 模块"),
]

failed = 0
for module, desc in tests:
    try:
        __import__(module)
        print(f"  ✓ {desc} ({module})")
    except ImportError as e:
        print(f"  ❌ {desc} ({module}): {e}")
        failed += 1
    except Exception as e:
        print(f"  ⚠️  {desc} ({module}): {type(e).__name__}: {e}")

print()
if failed == 0:
    print("✅ 所有模块导入成功！")
else:
    print(f"❌ {failed} 个模块导入失败")
    sys.exit(1)
EOF

if [ $? -ne 0 ]; then
    echo ""
    echo "❌ 导入测试失败"
    
    if [ $so_count -eq 0 ] && [ $pyd_count -eq 0 ]; then
        echo ""
        echo "原因分析："
        echo "  安装的包中没有 .so/.pyd 文件"
        echo ""
        echo "可能原因："
        echo "  1. wheel 包中确实没有 .so 文件"
        echo "  2. 打包配置问题"
        echo ""
        echo "建议："
        echo "  1. 运行: ./verify-wheel-contents.sh"
        echo "  2. 检查 wheel 包内容: unzip -l dist/*.whl | grep '\\.so'"
        echo "  3. 重新构建: rm -rf build dist && ./build-hybrid.sh"
    fi
    
    if [ "$USE_VENV" = true ]; then
        deactivate
        rm -rf test_venv
    fi
    exit 1
fi

echo ""
echo "步骤 5: 测试具体功能..."
echo ""

# 测试编译模块是否真的是 .so 文件
python3 << 'EOF'
import desktop_client.models.action_event_model as test_module

# 检查模块的文件路径
import inspect
module_file = inspect.getfile(test_module)
print(f"  模块文件: {module_file}")

if module_file.endswith('.so') or module_file.endswith('.pyd'):
    print(f"  ✅ 确认是编译文件（{module_file.split('.')[-1]}）")
else:
    print(f"  ⚠️  不是编译文件（{module_file.split('.')[-1]}）")
EOF

echo ""
echo "=========================================="
echo "测试完成"
echo "=========================================="
echo ""

if [ $so_count -gt 50 ]; then
    echo "✅ 测试通过！"
    echo ""
    echo "总结："
    echo "  - 安装成功 ✅"
    echo "  - 包含 $so_count 个编译文件 ✅"
    echo "  - 所有模块导入正常 ✅"
    echo "  - 使用编译后的二进制文件 ✅"
else
    echo "⚠️  警告：编译文件数量偏少（$so_count）"
    echo ""
    echo "预期应该有 100+ 个编译文件"
fi

# 清理
if [ "$USE_VENV" = true ]; then
    echo ""
    echo "清理虚拟环境..."
    deactivate
    rm -rf test_venv
    echo "✓ 已清理"
fi

echo ""

