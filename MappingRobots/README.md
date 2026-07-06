# MappingRobots

同城游 **镜像机器人 3.0** 多游戏自动化（M1～M4）。

## 快速开始

```powershell
cd D:\EdgeCloudEngine-Lite
$env:PYTHONPATH="D:\EdgeCloudEngine-Lite"

# 列出游戏库
python -m MappingRobots --list-games

# 从 MirrorRobotConfig 生成 lzsh 用例（M1-M4）
python -m MappingRobots --game lzsh --generate-cases

# 预览单条用例计划
python -m MappingRobots --game lzsh --case lzsh_m1_001 --dry-run

# 执行（需 MuMu + Appium + 可访问配置盘）
python -m MappingRobots --game lzsh --case lzsh_m1_001 --execute
```

## 目录

| 路径 | 说明 |
|------|------|
| `config/games/{abbr}.json` | 游戏 OCR：大厅、房间档位坐标 |
| `config/games_catalog.json` | 游戏 ID/缩写（Excel 不可用时 fallback） |
| `config/mirror_verify.json` | 设备与 RPA 参数 |
| `config/templates/*.ini` | MirrorRobotConfig 样例/模板 |
| `cases/{abbr}_m1_m4.json` | 生成的 M1-M4 用例 |
| `reports/{abbr}/` | 执行报告 |

## 游戏配置

`config/games/lzsh.json` 中：

- `hall.text`：大厅/玩法名称，**进入游戏后实时 OCR 识别并点击**（无则 `"skip": true`）
- `room_targets.*.text`：各档位 OCR 关键字（如「初级房」），**进房时实时 OCR 点击**
- 用例 `actors[].room` 为房间号，自动映射到 `room_targets` / `room_id_to_tier`
- **不再使用固定 click_ratio**；坐标来自 OCR 返回的 `rect`

## 执行 ID 与 1:N / N:1 关系

| ID | 含义 | 示例 |
|----|------|------|
| **case_id** | 逻辑用例（用例库稳定 ID） | `lzsh_m1_001` |
| **batch_id** | 一次套件/CLI 批次 | `batch_20260703_143022_a1b2c3d4` |
| **case_run_id** | 一次用例执行 | `cr_lzsh_m1_001_x7y8z9w0` |
| **rpa_exec_id** | 单条 RPA（通常每设备一条） | `rpa_mumu-0_a1b2c3d4_00` |
| **judgment_id** | 判定记录（规则或大模型） | `jdgm_cr_..._e5f6g7h8` |

关系：

- **1 : N**（默认）：1 个 `case_id` → 1 个 `case_run_id` → N 个 `rpa_exec_id`（4 台设备）
- **1 batch : N case_runs**：`--suite M1` 一次批次跑多条用例
- **N : 1**（共享局）：`--cases id1,id2 --shared-run` 多个 `case_id` 共用 1 个 `case_run_id`、同一批 RPA，分别判定

产物：`reports/{game}/{batch_id}/execution_manifest.json` 含索引 `case_id_to_rpa_exec_ids` 等。

## 判定引擎

`config/mirror_verify.json` → `judgment.mode`：

| mode | 说明 |
|------|------|
| `rules` | 规则引擎（TableSync / outcome，默认） |
| `llm` | 大模型判定（需配置聚合 API） |
| `hybrid` | 规则 + LLM 同时通过才算 PASS |

环境变量：`MIRROR_JUDGE_MODE`、`AGGREGATOR_BASE_URL`、`AGGREGATOR_API_KEY`、`AGGREGATOR_MODEL`

## 远程 OCR

默认调用：

```
POST http://192.168.102.144:9001/ocr/rapidocr
{"uuid": "...", "img": "http://<本机LAN>:<port>/<screenshot>.png"}
→ {"uuid": "...", "result": [{"text":"...", "rect":...}, ...]}
```

配置见 `config/mirror_verify.json` → `ocr`，或环境变量：

- `MIRROR_OCR_API_URL`
- `MIRROR_OCR_SERVE_HOST`（OCR 服务器能访问到的本机 IP，默认同网段自动探测）

流程：adb 截图 → 临时 HTTP 暴露给 OCR 服务 → 解析 `result` 找文字中心 → adb tap。

## 配置盘

运行时读写：`\\192.168.105.41\game\{abbr}\server_room\MirrorRobotConfig.ini`

本地无盘时使用 `config/templates/{abbr}_MirrorRobotConfig.sample.ini` 生成用例。

## 模块范围

- M1 一对多/多对一映射
- M2 主映射 Enable/RobotType/TimeOut
- M3 被动条件 Bout/Deposit/WinRate/Time（semi，需 GM 账号）
- M4 房间优先级

M5～M8 未纳入本次实现。
