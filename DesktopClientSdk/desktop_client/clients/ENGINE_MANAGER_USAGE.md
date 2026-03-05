# 引擎管理器使用说明

## 概述

引擎管理器 (`EngineManager`) 提供了在 WebDriver 和 Automator 引擎之间切换的功能。通过 `CloudEngineClient` 或直接使用 `EngineManager`，可以动态切换执行引擎。

## 功能特性

1. **引擎切换**: 可以在运行时切换使用 WebDriver 或 Automator 引擎
2. **统一接口**: 通过 `engine_proxy` 模块提供统一的 API 接口
3. **自动代理**: API 调用自动使用当前设置的引擎

## 使用方法

### 方法 1: 通过 CloudEngineClient

```python
from desktop_client.clients.cloud_engine_client import CloudEngineClient
from desktop_client.communications.base_comm_adapter import CommunicationConfig

# 创建客户端
config = CommunicationConfig(...)
client = CloudEngineClient(config)
client.init_client()

# 切换到 WebDriver 引擎
client.set_engine('webdriver')

# 切换到 Automator 引擎
client.set_engine('automator')

# 获取当前引擎类型
engine_type = client.get_engine_type()  # 返回 'webdriver' 或 'automator'

# 获取当前引擎实例
engine = client.get_current_engine()
```

### 方法 2: 直接使用 EngineManager

```python
from desktop_client.clients.engine_manager import EngineManager, EngineType

# 获取引擎管理器实例
manager = EngineManager.get_instance()

# 切换到 WebDriver 引擎
manager.set_engine(EngineType.WEBDRIVER)

# 切换到 Automator 引擎
manager.set_engine(EngineType.AUTOMATOR)

# 获取当前引擎类型
engine_type = manager.get_engine_type()  # 返回 EngineType 枚举

# 获取当前引擎实例
engine = manager.get_current_engine()
```

### 方法 3: 通过 engine_proxy API

```python
from desktop_client.api.engine_proxy import (
    set_engine, 
    get_engine_type, 
    get_current_engine,
    click,
    text,
    # ... 其他 API
)

# 切换到 WebDriver 引擎
set_engine('webdriver')

# 切换到 Automator 引擎
set_engine('automator')

# 获取当前引擎类型
engine_type = get_engine_type()

# 使用统一的 API（自动使用当前引擎）
click(100, 200)
text(selector, "Hello World")
```

## API 说明

### CloudEngineClient 方法

- **`set_engine(engine_type: str) -> bool`**
  - 设置当前使用的引擎
  - 参数: `engine_type` - 'webdriver' 或 'automator'
  - 返回: 是否设置成功

- **`get_engine_type() -> str`**
  - 获取当前引擎类型
  - 返回: 'webdriver' 或 'automator'

- **`get_current_engine() -> object`**
  - 获取当前执行引擎实例
  - 返回: 引擎实例对象

### EngineManager 方法

- **`set_engine(engine_type: EngineType) -> bool`**
  - 设置当前使用的引擎
  - 参数: `engine_type` - `EngineType.WEBDRIVER` 或 `EngineType.AUTOMATOR`
  - 返回: 是否设置成功

- **`get_engine_type() -> EngineType`**
  - 获取当前引擎类型
  - 返回: `EngineType` 枚举值

- **`get_current_engine() -> Optional[object]`**
  - 获取当前执行引擎实例
  - 返回: 引擎实例对象，如果未设置则返回 None

## 注意事项

1. 默认引擎为 Automator
2. 如果指定的引擎未加载，`set_engine()` 会返回 `False` 并记录错误日志
3. 如果当前引擎未设置，`get_current_engine()` 会尝试使用默认引擎（优先 Automator）
4. 某些 API 可能只在特定引擎中可用（如 `get_cookies()` 和 `request()` 仅支持 WebDriver）

## 示例

```python
from desktop_client.clients.cloud_engine_client import CloudEngineClient
from desktop_client.communications.base_comm_adapter import CommunicationConfig
from desktop_client.api.engine_proxy import set_engine, click, text
from desktop_client.api.by import By

# 初始化客户端
config = CommunicationConfig(...)
client = CloudEngineClient(config)
client.init_client()

# 切换到 WebDriver 引擎进行 Web 自动化
client.set_engine('webdriver')
click(100, 200)

# 切换到 Automator 引擎进行桌面应用自动化
client.set_engine('automator')
selector = By.text("登录")
click_by_selector(selector)

# 或者使用 engine_proxy 的统一接口
set_engine('webdriver')
text(selector, "输入内容")
```

