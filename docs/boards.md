# 新增 nRF52840 开发板

顶层 CMake 根据 `BOARD` 加载 `boards/<板名>/`，默认值为 `pca10059`。`src/` 提供 nRF52840 通用逻辑，板型头文件、引脚、LED 有效电平、按键上下拉和 Flash 分区定义放在对应板目录。先以 PCA10059 的板文件为模板，根据目标板原理图和 bootloader 文档逐项核对。 [板选择](../CMakeLists.txt) · [PCA10059 实现](../boards/pca10059/)

## 板目录需要实现的部分

| 文件 | 内容 |
| --- | --- |
| `CMakeLists.txt` | 将板级 C 源文件加入 `canokey-nrf52840`，通过 `LINKER:-T,<路径>` 指定链接脚本，并把脚本加入目标的 `LINK_DEPENDS` |
| `gpio.c` | 实现 `board_gpio_init()`、`board_button_pressed()`、`led_on()`、`led_off()`。按键返回逻辑上的按下状态，LED 函数处理实际有效电平。板级头文件在这里包含 |
| `sdk_config.h` | 配置 `nrfx_usbd`、`nrf_crypto` 与 CC310 后端，使能板上需要的 SDK 驱动和算法 |
| `crypto_config.h` | 提供 TF-PSA-Crypto 的配置。顶层 CMake 默认读取该板目录下的文件，应覆盖仍由软件实现的算法及其依赖 |
| `nrf52840.ld` | 描述应用、数据、RAM、栈与启动代码的布局 |

接口示例见 [GPIO 实现](../boards/pca10059/gpio.c) 和 [板级链接配置](../boards/pca10059/CMakeLists.txt)。[`src/board.h`](../src/board.h) 定义按键适配的入口，LED 接口由 Core 提供。通用代码继续使用这些接口。

## Flash 和链接脚本

1. 根据板载 bootloader、MBR、可能存在的 SoftDevice 和保留页确定向量表及应用起点。PCA10059 的 `0x1000` 应用于出厂 Nordic USB bootloader 布局。目标板需要按其实际引导链设置相应的地址及 RAM 保留区。
2. 划分互不重叠的应用区和 `STORAGE` 区，使存储边界按 4 KiB 擦除页对齐。`__lfs_begin`、`__lfs_end` 定义 LittleFS 范围。`__config_begin` 指向紧随其后的两个配置页。设备现有数据的兼容性取决于这些地址、文件系统块数和存储格式。
3. 保留与 nRF52840 启动对象及运行库相配的向量表、`Reset_Handler`、栈、`.data`、`.bss` 和 TLS 布局。保留 `.crypto_data` 及 `__start_crypto_data` / `__stop_crypto_data`，供 SDK 注册加密后端。 [当前链接脚本](../boards/pca10059/nrf52840.ld) · [存储初始化](../src/storage.c)

Admin 容量查询以单字节回报 LittleFS 的总 KiB。若新布局的 LittleFS 超过 255 KiB，需要同时更新容量回报格式和管理端的解析。 [Admin 协议定义](../deps/canokey-core/include/admin.h)

## 构建和上板验证

在 CLion 中为目标板建立独立 CMake 配置，使用 `-DBOARD=<板名>`，其余工具链参数见 [配置开发环境](development.md)。先构建 `canokey-nrf52840`，用 `.map` 和 `llvm-readelf -lW` 检查 Flash 加载地址，再按该板 bootloader 或 SWD 调试器的流程刷写。当前工程仅为 `BOARD=pca10059` 自动打包 Nordic USB DFU ZIP，新板可使用 ELF / HEX，或在板级配置中接入与其 bootloader 匹配的打包流程。 [构建产物](firmware.md#构建与打包)

用测试板确认 USB 枚举、管理接口回报的硬件型号和容量、按键确认和 LED，再验证目标 Applet 的基本操作。对于提供固件升级的板，也应验证同布局升级后的旧凭据可用。可参考 [Windows 实机测试](../test-real/README.md) 和 [升级前后的检查方法](firmware.md#固件升级与密钥保留)。
