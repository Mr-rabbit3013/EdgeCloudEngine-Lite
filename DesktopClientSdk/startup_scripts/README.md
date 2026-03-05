# 原生机器人启动脚本

本目录包含三个平台的启动脚本，用于启动原生机器人。

## 文件说明

### Mac平台
- `start_mac.sh` - Mac平台启动脚本（Shell脚本）

### Linux平台
- `start_linux.sh` - Linux平台启动脚本（Shell脚本）
- `start_linux.py` - Linux平台启动脚本（Python脚本，包含浏览器初始化）

### Windows平台
- `start_win.bat` - Windows平台启动脚本（批处理脚本）
- `start_win.py` - Windows平台启动脚本（Python脚本，包含浏览器初始化）

## 功能特性

- **Mac平台**: 直接调用主程序，不初始化浏览器
- **Linux平台**: 自动初始化Chrome浏览器并打开官网 http://www.autobeeagent.com
- **Windows平台**: 自动初始化Chrome浏览器并打开官网 http://www.autobeeagent.com

## 使用方法

### Mac平台

```bash
./startup_scripts/start_mac.sh \
  --robot_id "your_robot_id" \
  --user_id "your_user_id" \
  --user_client_id "your_user_client_id" \
  --auto_mm_target_id "your_auto_mm_target_id" \
  --robot_target_id "your_robot_target_id" \
  --access_key_id "your_access_key_id" \
  --access_token "your_access_token" \
  --bucket_name "your_bucket_name" \
  --instance_id "your_instance_id" \
  --oss_endpoint "your_oss_endpoint" \
  --region_id "your_region_id" \
  --rpc_share_key "your_rpc_share_key" \
  --server_uri "your_server_uri" \
  [--config_id "config_id"] \
  [--run_mode "LOCAL"]
```

### Linux平台

```bash
./startup_scripts/start_linux.sh \
  --robot_id "your_robot_id" \
  --user_id "your_user_id" \
  --user_client_id "your_user_client_id" \
  --auto_mm_target_id "your_auto_mm_target_id" \
  --robot_target_id "your_robot_target_id" \
  --access_key_id "your_access_key_id" \
  --access_token "your_access_token" \
  --bucket_name "your_bucket_name" \
  --instance_id "your_instance_id" \
  --oss_endpoint "your_oss_endpoint" \
  --region_id "your_region_id" \
  --rpc_share_key "your_rpc_share_key" \
  --server_uri "your_server_uri" \
  [--config_id "config_id"] \
  [--run_mode "LOCAL"]
```

### Windows平台

```cmd
startup_scripts\start_win.bat ^
  --robot_id "your_robot_id" ^
  --user_id "your_user_id" ^
  --user_client_id "your_user_client_id" ^
  --auto_mm_target_id "your_auto_mm_target_id" ^
  --robot_target_id "your_robot_target_id" ^
  --access_key_id "your_access_key_id" ^
  --access_token "your_access_token" ^
  --bucket_name "your_bucket_name" ^
  --instance_id "your_instance_id" ^
  --oss_endpoint "your_oss_endpoint" ^
  --region_id "your_region_id" ^
  --rpc_share_key "your_rpc_share_key" ^
  --server_uri "your_server_uri" ^
  [--config_id "config_id"] ^
  [--run_mode "LOCAL"]
```

## 参数说明

### 必需参数

- `--robot_id`: 机器人ID
- `--user_id`: 用户ID
- `--user_client_id`: 用户客户端ID
- `--auto_mm_target_id`: AutoMM目标ID
- `--robot_target_id`: 机器人目标ID
- `--access_key_id`: Access Key ID
- `--access_token`: Access Token
- `--bucket_name`: OSS桶名称
- `--instance_id`: MQTT实例ID
- `--oss_endpoint`: OSS端点
- `--region_id`: 区域ID
- `--rpc_share_key`: RPC共享密钥
- `--server_uri`: MQTT服务器URI

### 可选参数

- `--config_id`: 配置ID（默认值: `97ab99413570e0887b8474f3aeb6c587`）
- `--run_mode`: 运行模式（默认值: `LOCAL`）

## 注意事项

1. **Linux和Windows平台**: 脚本会自动初始化Chrome浏览器并打开官网。确保系统已安装Chrome浏览器和Playwright。
2. **浏览器初始化**: 浏览器初始化在后台线程中执行，不会阻塞主程序的启动。
3. **权限**: Mac和Linux的Shell脚本需要执行权限，如果遇到权限问题，请使用 `chmod +x` 命令添加执行权限。

## 依赖要求

- Python 3.x
- desktop_client 模块
- Playwright（Linux和Windows平台需要）
- Chrome浏览器（Linux和Windows平台需要）

## 故障排除

### 浏览器初始化失败

如果浏览器初始化失败，请检查：
1. Chrome浏览器是否已正确安装
2. Playwright是否已正确安装：`playwright install chromium`
3. 系统环境变量是否正确配置

### 权限问题（Mac/Linux）

如果遇到权限问题，请执行：
```bash
chmod +x startup_scripts/start_mac.sh
chmod +x startup_scripts/start_linux.sh
```

