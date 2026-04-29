## Legal and Ethical Notice / 法律与伦理声明

本项目为个人学习、研究和自用性质的非官方开源项目，主要用于探索通过公开可访问的 HID 通信接口控制本人合法拥有的键盘灯光效果。项目不隶属于 MelGeek，也未获得 MelGeek 官方授权、认证或背书。

### 1. 非官方声明

本项目不是 MelGeek 官方软件、驱动或工具，也不是 MelGeek Hive 的替代品。  
项目中提到的 MelGeek、MADE68、MADE68PRO+、Hive 等名称仅用于说明兼容设备和技术背景，其商标、产品名称及相关权利归原权利人所有。

### 2. 使用范围

本项目仅用于：

- 个人设备的灯光控制实验；
- HID 通信学习与兼容性研究；
- 本地自动化状态提示，例如编译成功、编译失败、程序异常等场景。

本项目不用于：

- 绕过账号、授权、加密、付费功能或访问控制；
- 修改、破解、刷写或提取键盘固件；
- 反编译、分发或篡改 MelGeek Hive 的源码、资源或程序文件；
- 商业销售、批量部署或冒充官方工具。

### 3. 逆向边界说明

本项目的控制数据来自用户对本人合法拥有设备的正常使用观察，包括网页端 Hive 与键盘之间的 HID 通信行为记录。  
项目仅复现必要的灯光控制数据包，用于实现设备互操作和本地自动化控制。

本项目不包含：

- MelGeek Hive 的源码；
- MelGeek Hive 的二进制文件；
- 官方固件文件；
- 厂商私有资源；
- 破解授权、绕过保护或规避安全机制的代码。

### 4. 风险提示

使用本项目可能存在以下风险：

- 不同固件版本、不同批次设备可能不兼容；
- 错误 HID 数据包可能导致灯光异常、设备无响应或需要重新插拔；
- 使用非官方工具可能影响厂商售后判断；
- 项目作者不保证该工具适用于所有 MADE68 系列设备。

使用者应自行确认设备型号、固件版本和使用环境，并自行承担使用风险。

### 5. 责任限制

本项目按“现状”提供，不提供任何明示或暗示担保。  
因使用、修改、分发本项目造成的设备异常、数据损失、保修争议或其他后果，项目作者不承担责任。

### 6. 厂商沟通与移除请求

如果 MelGeek 或相关权利方认为本项目中的内容存在不当使用、商标混淆、协议披露过度或其他问题，请通过 Issue 或邮件联系项目维护者。  
项目维护者愿意在合理范围内修改说明、移除争议内容或调整项目表达方式。

### 7. 开源伦理

本项目尊重硬件厂商的研发成果，也尊重用户对其合法购买硬件进行本地自动化控制和互操作研究的需求。  
项目目标不是破解、复制或替代官方软件，而是为个人设备提供更灵活的本地灯光控制能力。

# MADE68PRO+ ZG Lighting Control

Windows project for controlling MelGeek MADE68PRO+ ZG lighting without MelGeek Hive.

Verified device information:

- VID: `0x0416`
- PID: `0x0110`
- Control interface: `interface_number = 1`
- Usage page: `65376`
- Usage: `97`

## Install

```powershell
cd "C:\Users\FUNSKII\Desktop\KEYBD_CT"
py -m pip install -r requirements.txt
```

## Run The GUI

After packaging:

```powershell
cd "C:\Users\FUNSKII\Desktop\KEYBD_CT"
.\dist\MADE68_Lighting.exe
```

From source:

```powershell
cd "C:\Users\FUNSKII\Desktop\KEYBD_CT"
py made68_gui.py
```

## Build EXE

```powershell
cd "C:\Users\FUNSKII\Desktop\KEYBD_CT"
.\build_exe.bat
```

The generated executable is:

```text
C:\Users\FUNSKII\Desktop\KEYBD_CT\dist\MADE68_Lighting.exe
```

## GUI Pages

- `Lighting`: Backlight and Box light control.
- `Coding`: automation controls for build result lights and Binance USD-M Futures testnet PnL lights.
- `Settings`: reserved page.

### Lighting Page

- Backlight static colors.
- Backlight native dynamic effects and speed control.
- Box light static color blocks.
- Box light native dynamic effects.
- Box light HSV control.

### Coding Page: Build Result

The `Build Result` switch starts an in-app UDP listener on `0.0.0.0:10203`.

Expected messages:

```json
{"compile":1}
{"error":1}
```

This is compatible with the VSCode `notifybuildresult` extension settings already used by this project.

### Coding Page: Binance USD-M Testnet

The Binance panel reads Binance USD-M Futures testnet data and maps PnL to keyboard brightness.

- Positive PnL: green.
- Negative PnL: red.
- Zero PnL: white.
- `Max PnL`: the USDT PnL value that maps to maximum brightness.
- `Backlight Max`: maximum Backlight brightness.
- `Box Max`: maximum Box light brightness.
- `Mode = position`: monitor one symbol position.
- `Mode = trade`: estimate PnL for one order ID using fills and current mark price.

API keys can be typed into the GUI or supplied with environment variables:

```powershell
setx BINANCE_FUTURES_TESTNET_API_KEY "your_testnet_key"
setx BINANCE_FUTURES_TESTNET_API_SECRET "your_testnet_secret"
```

Use read-only API keys. This project does not submit, modify, or cancel Binance orders.

## Command Line

```powershell
py made68_light.py panel red
py made68_light.py panel green
py made68_light.py panel blue

py made68_light.py box 0
py made68_light.py box 1
py made68_light.py box 2

py made68_light.py all red
py made68_light.py all green
py made68_light.py flash red
py made68_light.py demo
```

Debug:

```powershell
py made68_light.py devices
py made68_light.py panel red --verbose
py made68_light.py try-panel red
```

Build result listener from CLI:

```powershell
py coding_lights.py listen
py coding_lights.py success
py coding_lights.py failure
```

Binance testnet from CLI:

```powershell
py binance_lights.py position BTCUSDT --dry-run
py binance_lights.py monitor BTCUSDT --max-pnl 5
py binance_lights.py monitor-trade BTCUSDT --order-id 123456 --leg-side LONG --max-pnl 5
```

## Python API

```python
from made68_light import set_panel, set_box, set_all, flash

set_panel("blue")
set_box(0)
set_all("green")
flash("red", count=5, interval=0.2)
```

## HID Write Detail

Captured light packets are padded to 64 bytes.

On Windows, `hidapi` expects the first byte passed to `write()` to be the HID report ID. The script therefore defaults to `report0_65` mode:

```text
[0x00 report id] + [64-byte captured packet]
```

So `h.write()` receives a 65-byte list, while the real captured packet remains 64 bytes.
