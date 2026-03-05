# 打包脚本使用说明

本目录包含跨平台打包脚本，用于对启动脚本进行加密处理并生成对应平台的输出。

## 文件说明

- `build_package.py` - 跨平台打包脚本（Python，可在Linux/Windows/Mac上运行）
- `build_package.sh` - Linux/Mac平台便捷执行脚本
- `build_package.bat` - Windows平台便捷执行脚本

## 功能特性

- ✅ 跨平台支持：可在Linux、Windows、Mac上运行
- ✅ 自动检测操作系统并生成对应平台的输出
- ✅ 使用PyArmor对Python文件进行加密
- ✅ 自动安装PyArmor（如果未安装）
- ✅ 自动复制必要的启动脚本和运行时文件

## 使用方法

### Linux平台

```bash
# 方式1：使用Shell脚本（推荐）
./build_package.sh

# 方式2：直接使用Python脚本
python3 build_package.py

# 指定目标平台
python3 build_package.py --platform linux    # 构建Linux平台
python3 build_package.py --platform windows  # 构建Windows平台
python3 build_package.py --platform all      # 构建所有平台
```

### Windows平台

```cmd
REM 方式1：使用批处理脚本（推荐）
build_package.bat

REM 方式2：直接使用Python脚本
python build_package.py

REM 指定目标平台
python build_package.py --platform windows  # 构建Windows平台
python build_package.py --platform linux   # 构建Linux平台
python build_package.py --platform all     # 构建所有平台
```

### Mac平台

```bash
# 方式1：使用Shell脚本（推荐）
./build_package.sh

# 方式2：直接使用Python脚本
python3 build_package.py

# 指定目标平台
python3 build_package.py --platform mac     # 构建Mac平台
python3 build_package.py --platform linux   # 构建Linux平台
python3 build_package.py --platform all     # 构建所有平台
```

### 命令行参数

- `--platform` 或 `-p`: 指定目标平台
  - `all`: 构建所有平台（Linux、Windows、Mac）
  - `linux`: 仅构建Linux平台
  - `windows`: 仅构建Windows平台
  - `mac`: 仅构建Mac平台
  - 不指定：根据当前操作系统自动选择

## 输出结构

打包完成后，会在 `output/` 目录下生成对应平台的文件：

```
output/
├── linux/
│   ├── start_linux.py          # 加密后的Python脚本
│   ├── start_linux.sh          # Shell启动脚本
│   └── pyarmor_runtime_000000/ # PyArmor运行时
│       ├── __init__.py
│       └── pyarmor_runtime.so
├── windows/
│   ├── start_win.py            # 加密后的Python脚本
│   ├── start_win.bat           # 批处理启动脚本
│   └── pyarmor_runtime_000000/ # PyArmor运行时
│       ├── __init__.py
│       └── pyarmor_runtime.pyd
└── mac/
    └── start_mac.sh            # Mac启动脚本（不加密）
```

## 工作原理

1. **检测操作系统**：自动识别当前运行的操作系统
2. **检查PyArmor**：如果未安装，自动安装PyArmor
3. **清理输出目录**：删除旧的输出文件
4. **加密Python文件**：
   - Linux平台：加密 `start_linux.py`
   - Windows平台：加密 `start_win.py`
   - Mac平台：不加密，直接复制脚本
5. **复制必要文件**：复制启动脚本和PyArmor运行时文件

## 依赖要求

- Python 3.x
- PyArmor（脚本会自动安装）

## 注意事项

1. **首次运行**：如果未安装PyArmor，脚本会自动安装，可能需要一些时间
2. **权限问题**（Linux/Mac）：如果遇到权限问题，请使用 `chmod +x build_package.sh` 添加执行权限
3. **输出目录**：每次运行会清理 `output/` 目录，请确保重要文件已备份
4. **跨平台构建**：在未知操作系统上运行时会构建所有平台的输出

## 故障排除

### PyArmor安装失败

如果PyArmor安装失败，可以手动安装：

```bash
pip install pyarmor
# 或
pip3 install pyarmor
```

### 权限问题（Linux/Mac）

```bash
chmod +x build_package.sh
```

### Python版本问题

确保使用Python 3.x：

```bash
python3 --version
```

## 示例输出

```
============================================================
开始打包启动脚本
============================================================
操作系统: Linux 5.15.0
Python版本: 3.9.0
脚本目录: /path/to/startup_scripts
输出目录: /path/to/startup_scripts/output
✓ 已安装 PyArmor: PyArmor 8.x.x

清理输出目录: /path/to/startup_scripts/output

==================================================
构建 Linux 平台输出
==================================================
  正在加密 start_linux.py...
  ✓ 已加密并复制到 output/linux/start_linux.py
  ✓ 已复制PyArmor运行时到 output/linux/pyarmor_runtime_000000
  ✓ 已复制 start_linux.sh 到 output/linux

✓ Linux 平台构建完成: output/linux

============================================================
✅ 打包完成！
============================================================
输出目录: /path/to/startup_scripts/output
```

