# 加密版启动脚本说明

本目录包含三个平台的启动脚本，其中Linux和Windows平台的Python脚本已使用PyArmor加密。

## 目录结构

```
startup_scripts/
├── mac/                    # Mac平台（未加密）
│   └── start_mac.sh
├── linux/                  # Linux平台（已加密）
│   ├── start_linux.py      # 加密后的Python脚本
│   ├── start_linux.sh      # 启动脚本
│   └── pyarmor_runtime_000000/  # PyArmor运行时
└── windows/                # Windows平台（已加密）
    ├── start_win.py        # 加密后的Python脚本
    ├── start_win.bat       # 启动脚本
    └── pyarmor_runtime_000000/  # PyArmor运行时
```

## 加密说明

- **Mac平台**: 使用原始脚本，不进行加密
- **Linux平台**: Python脚本已使用PyArmor加密，包含运行时依赖
- **Windows平台**: Python脚本已使用PyArmor加密，包含运行时依赖

## 使用方法

### Mac平台

```bash
cd startup_scripts/mac
./start_mac.sh \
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
  --server_uri "your_server_uri"
```

### Linux平台

```bash
cd startup_scripts/linux
./start_linux.sh \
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
  --server_uri "your_server_uri"
```

### Windows平台

```cmd
cd startup_scripts\windows
start_win.bat ^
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
  --server_uri "your_server_uri"
```

## 重要提示

1. **PyArmor运行时**: Linux和Windows目录中的`pyarmor_runtime_000000`目录必须与加密后的Python脚本在同一目录下，否则脚本无法运行。

2. **路径设置**: 启动脚本已自动设置PYTHONPATH，确保可以找到PyArmor运行时和项目模块。

3. **文件完整性**: 请确保以下文件完整：
   - 加密后的Python脚本（`start_linux.py` / `start_win.py`）
   - PyArmor运行时目录（`pyarmor_runtime_000000/`）
   - 启动脚本（`start_linux.sh` / `start_win.bat`）

4. **重新加密**: 如果需要重新加密脚本，请运行：
   ```bash
   cd startup_scripts
   bash encrypt_scripts.sh
   ```

## 参数说明

所有平台的参数相同，请参考主README.md文件中的参数说明。

## 故障排除

### 导入错误

如果遇到 `ImportError: cannot import name '__pyarmor__'` 错误：
- 确保 `pyarmor_runtime_000000` 目录与加密脚本在同一目录
- 检查PYTHONPATH是否正确设置

### 权限问题（Linux/Mac）

如果遇到权限问题：
```bash
chmod +x startup_scripts/linux/start_linux.sh
chmod +x startup_scripts/mac/start_mac.sh
```

### 浏览器初始化失败

如果浏览器初始化失败，请检查：
- Chrome浏览器是否已正确安装
- Playwright是否已正确安装：`playwright install chromium`

