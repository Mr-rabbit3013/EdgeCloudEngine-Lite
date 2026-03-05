# 📦 三包部署方案

## 生成的包

现在总共有 **3 个独立的包**：

### 1. bee-uiautomation (UI自动化库)

```
文件: bee_uiautomation-1.0.0-py3-none-any.whl (161KB)
类型: Python 源码
用途: Windows UI自动化底层库
依赖: comtypes, six
```

### 2. autobeerobot (核心业务包)

```
文件: autobeerobot-0.0.32-cp39-cp39-macosx_10_9_universal2.whl (6.4MB)
类型: Cython 编译（.so 二进制，无源码）
用途: 核心业务逻辑
依赖: bee-uiautomation>=1.0.0
平台: 编译平台特定（当前为 macOS）
```

### 3. bee-robot-starter (启动器)

```
文件: bee_robot_starter-1.0.0-py3-none-any.whl (12KB)
类型: Python 源码
用途: 机器人启动入口（命令行工具）
依赖: AutoBeeRobot>=0.0.32
```

## 📦 包的关系

```
bee-robot-starter (启动器)
  └─ 依赖 autobeerobot (核心)
       └─ 依赖 bee-uiautomation (UI库)
```

## 🚀 安装顺序

### 方式一：按顺序手动安装（推荐）

```bash
# 1. 先安装底层库
pip3 install dist/bee_uiautomation-1.0.0-py3-none-any.whl

# 2. 再安装核心包
pip3 install dist/autobeerobot-0.0.32-cp39-cp39-macosx_10_9_universal2.whl

# 3. 最后安装启动器
pip3 install dist/bee_robot_starter-1.0.0-py3-none-any.whl
```

### 方式二：使用 --find-links（自动解决依赖）

```bash
# 一行命令，自动按依赖顺序安装
pip3 install --find-links=dist/ dist/bee_robot_starter-1.0.0-py3-none-any.whl
```

## 🎯 使用方法

### 方法 1: 作为 Python 模块运行

```bash
python3 -m robot_start \
  --robot_id=xxx \
  --user_id=xxx \
  --access_key_id=xxx \
  --access_token=xxx \
  [其他参数]
```

### 方法 2: 使用命令行工具（如果配置了 entry_points）

```bash
bee-robot \
  --robot_id=xxx \
  --user_id=xxx \
  --access_key_id=xxx \
  --access_token=xxx \
  [其他参数]
```

### 方法 3: 直接使用 desktop_client

```bash
# 也可以直接运行核心包
python3 -m desktop_client [参数]
```

## 📂 包的用途区分

| 包 | 用途 | 何时使用 |
|---|------|---------|
| bee-uiautomation | UI自动化库 | 作为依赖自动安装 |
| autobeerobot | 核心业务逻辑 | 作为依赖自动安装 |
| bee-robot-starter | 启动入口 | **主要使用这个** |

## 🔧 重新构建所有包

```bash
cd /Users/lingzhi/Workplace/AI_Workplace/CloudEngine/apps/desktop/BeeDesktopClientSdk

# 清理
rm -rf ./dist/*.whl ./build/

# 1. 打包 uiautomation
python3 setup_uiautomation.py bdist_wheel

# 2. Cython 编译 desktop_client
./build-cython.sh

# 3. 打包 robot_start
python3 setup_robot_start.py bdist_wheel

# 查看结果
ls -lh dist/
```

## ⚠️ 重要提示

### 平台兼容性

当前的 `autobeerobot-0.0.32-cp39-cp39-macosx_10_9_universal2.whl` 是在 macOS 上编译的，**只能在 macOS 上运行**。

**如果需要在 Linux ARM64 服务器上运行**：

```bash
# 1. 打包源码
./pack-source-for-linux.sh

# 2. 上传到服务器
scp ../BeeDesktopClientSdk-src-for-linux.tar.gz user@your-server:/app/

# 3. 在服务器上编译
ssh user@your-server
cd /app
tar xzf BeeDesktopClientSdk-src-for-linux.tar.gz
cd BeeDesktopClientSdk

# 安装编译工具
apt-get install -y python3-dev gcc g++
pip3 install Cython wheel

# 编译（会生成 Linux ARM64 版本）
python3 setup_uiautomation.py bdist_wheel
./build-cython.sh
python3 setup_robot_start.py bdist_wheel

# 4. 安装
pip3 install --find-links=dist/ dist/bee_robot_starter-*.whl

# 5. 运行
python3 -m robot_start [参数]
```

## 📊 文件大小对比

```
总大小: 6.4MB + 161KB + 12KB = ~6.58MB

bee_uiautomation:     161KB (0.15MB)
autobeerobot:         6.4MB  (二进制，无源码)
bee_robot_starter:    12KB   (0.01MB)
```

## ✅ 优势

1. ✅ **模块化设计** - 三个包各司其职
2. ✅ **无源码泄露** - autobeerobot 全部二进制
3. ✅ **灵活部署** - 可以单独更新某个包
4. ✅ **清晰依赖** - 依赖关系明确

## 🎯 推荐使用方式

### 开发环境

```bash
# 使用 robot_start 模块
python3 -m robot_start [参数]
```

### 生产环境

```bash
# 同样使用 robot_start
python3 -m robot_start [参数]

# 或直接使用 desktop_client
python3 -m desktop_client [参数]
```

## 📝 快速参考

```bash
# 安装所有包
pip3 install --find-links=dist/ dist/bee_robot_starter-1.0.0-py3-none-any.whl

# 运行
python3 -m robot_start \
  --robot_id=FWRobotBYMINI323 \
  --user_id=xxx \
  --user_client_id=xxx \
  --auto_mm_target_id=xxx \
  --robot_target_id=xxx \
  --access_key_id=xxx \
  --access_token=xxx \
  --bucket_name=xxx \
  --instance_id=xxx \
  --oss_endpoint=xxx \
  --region_id=xxx \
  --rpc_share_key=xxx \
  --server_uri=xxx \
  --config_id=xxx \
  --run_mode=LOCAL \
  --open_site=http://www.autobeeagent.com
```

---

**所有包已生成在 dist/ 目录中！** 🎉

