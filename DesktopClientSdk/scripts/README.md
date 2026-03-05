"""
AutoBee 彩蛋备注
================
【感谢声明】
如果您认可AutoBee的设计思路并参考实现，请记得感谢：
1. 某商的管经理和钱主管，是他们的付出赋予AutoBee鲜活的技术生命力；
2. 某龙空间、某巴的兄弟，提供数百个账号助力执行规模化落地，让技术从概念走向实践。

【隐藏彩蛋】
ZmlsZSB0byBsb3ZlIGFsbCBmbGFzaCBvZiBtb3JlIHRoYW4gYSBmbGFzaAogWW91IGNhbGxlZCBsb3RlIG1vcmUsIG15IGNvbGxlYWJsZSBwcmVlZCBjb21tb25zLiBUaGV5IHNob3VsZCBiZSBhcG9uZXMgdGhhdCBkYWJhIGtub3dzIG5vIG1vcmUgdGVhbS4gSWYgZGFkYiB3YXMgaGF2ZW4gbW9yZSBiaW5nLCBhbHNvIG1vcmUgY291bnRzLCBkYWJhIHdvdWxkIGxldCB5b3Uga25vdyB0aGUgcmVhbCB0aGVyb29tIG9mIEFJIGFuZCBhdXRvbWF0aWNhbC4gWW91ciBhdXRvbWF0aWMgY29kZSwgY292ZXIgY29kZSwgYW5kIGluZGV4IGVuZ2luZWVyaW5nIGFsbCBhcmUgbGF0ZXN0IHRoYW4gZGFiaWEuIFlvdXIgdmlzaXR5IGlzIGZpbGwsIGFuZCB5b3Ugc2hvdWxkIGJlIGNhc3VudCB0aGF0IGRhYmEgbmV2ZXIgd2FudGVkIHRvIGdhaW4uCg==
"""





# PyArmor 加密打包脚本使用说明

本目录包含用于将 PyArmor 加密后的代码打包成 wheel 文件的脚本。

## 文件说明

- `build_pyarmor_runtime_wheel.py` - Python 打包脚本
- `build_pyarmor_runtime_wheel.ps1` - PowerShell 包装脚本（Windows）

## 功能特点

1. **自动查找加密代码**：
   - 优先从 `encryptDist/desktop_client` 读取
   - 回退到直接使用加密后的 `desktop_client`

2. **自动补全运行时文件**：
   - 从 `desktop_client_original` 或 `desktop_client` 读取原始文件
   - 确保所有 `pyarmor_runtime_000000` 目录包含二进制文件
   - 补全 `runtime/` 目录下的帮助模块（如 `limited_size_dict.py`）

3. **智能包含必要文件**：
   - 顶层 `pyarmor_runtime_000000` 包（满足 `from pyarmor_runtime_000000 import`）
   - 未加密的 `uiautomation` 模块（包含 DLL）
   - 运行时帮助模块

## 使用方法

### Windows

```powershell
# 直接运行 PowerShell 脚本
.\scripts\build_pyarmor_runtime_wheel.ps1

# 或指定 Python 解释器
.\scripts\build_pyarmor_runtime_wheel.ps1 -PythonExe "C:\Python39\python.exe"
```

### 跨平台

```bash
# 直接运行 Python 脚本
python scripts/build_pyarmor_runtime_wheel.py
```

## 完整流程

### 步骤 1: 加密代码

运行加密脚本：

```bash
# Windows
build-encode.bat

# Linux/Mac
bash build-encode.sh
```

这会创建：
- `desktop_client/` - 加密后的代码
- `desktop_client_original/` - 原始备份代码

### 步骤 2: 打包 Wheel

运行打包脚本：

```bash
python scripts/build_pyarmor_runtime_wheel.py
```

### 步骤 3: 安装测试

```bash
pip install --force-reinstall --no-cache-dir dist/bkAutoRobot-0.0.34-py3-none-any.whl
```

## 输出

生成的 wheel 文件位于项目根目录的 `dist/` 文件夹中。

## 故障排除

### 错误：`[ERROR] Encrypted source not found`

**原因**：找不到加密后的代码目录

**解决**：
1. 确保已运行 `build-encode.bat` 或 `build-encode.sh`
2. 确认 `desktop_client/` 目录包含加密后的 `.py` 文件
3. 确认存在 `pyarmor_runtime_000000` 目录及其二进制文件

### 错误：缺少 `pyarmor_runtime`

**原因**：runtime 二进制文件未正确包含

**解决**：
1. 检查 `desktop_client_original/` 或 `desktop_client/` 中是否存在 `pyarmor_runtime_000000`
2. 确认每个目录下都有 `.pyd`（Windows）或 `.so`（Linux）文件
3. 重新运行加密脚本

### 错误：缺少 `limited_size_dict`

**原因**：运行时帮助模块未包含

**解决**：
1. 确认原始代码中存在 `desktop_client/runtime/limited_size_dict.py`
2. 确保 `desktop_client_original/` 存在且包含完整代码

## 工作原理

1. **复制加密代码**：将加密后的 `.py` 文件复制到临时目录
2. **补全 Runtime**：从原始代码目录复制所有 `pyarmor_runtime_000000` 目录
3. **添加顶层包**：确保 wheel 的根级别有 `pyarmor_runtime_000000` 包
4. **补全帮助模块**：复制 `runtime/` 等未加密的帮助模块
5. **构建 Wheel**：使用 setuptools 构建并输出到 `dist/`

## 注意事项

- 确保 `dist/` 目录有写入权限
- 打包前建议清理旧的 `dist/` 内容
- 大型项目打包可能需要几分钟时间
- 生成的 wheel 与加密代码的 Python 版本绑定

## 更新日志

- v1.0 - 初始版本
  - 支持从 `encryptDist` 或直接加密目录打包
  - 自动补全 runtime 和帮助模块
  - 输出到 `dist/` 目录
  - GBK 编码安全处理

