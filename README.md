# CanoKey nRF52840

这个项目将 CanoKey Core 移植到 Nordic nRF52840。当前板级目标为 nRF52840 USB Dongle（PCA10059），可作为 USB 安全密钥使用。固件提供 FIDO2 / CTAP、OpenPGP、PIV、OATH、设备管理和静态密码功能。默认使用 USB，NFC 关闭。 [CanoKey Core 上游仓库](https://github.com/canokeys/canokey-core)

应用使用 nRF5 SDK 17.1.1 的 USB 驱动和 `nrf_crypto`，通过 CryptoCell 310 加速随机数、AES-128、SHA-1、SHA-256 和部分椭圆曲线操作。RSA 仍由上游软件实现。密钥和应用数据存于片内 Flash 的 LittleFS，当前 PCA10059 布局给文件系统分配 248 KiB，另有两个配置页。 [加密适配](src/crypto) · [存储实现](src/storage.c) · [板级布局](boards/pca10059/nrf52840.ld)

## 使用文档

| 目标 | 指南 |
| --- | --- |
| 安装 SDK、Arm 工具链、Python 和 nRF Util，在 CLion 中加载项目 | [配置开发环境](docs/development.md) |
| 适配另一款 nRF52840 板，维护板级接口和 Flash 布局 | [新增开发板](docs/boards.md) |
| 构建 `MinSizeRel`、生成 DFU 包、首次刷写和保留数据升级 | [构建、刷写与升级](docs/firmware.md) |
| 生成证书，写入 FIDO / PIV Attestation、OpenPGP 资料与 Admin 序列号 | [出厂初始化工具](tools/README.md) |
| 在 Windows 上运行硬件测试 | [实机测试](test-real/README.md) |

## 仓库结构

| 路径 | 职责 |
| --- | --- |
| [`deps/canokey-core/`](deps/canokey-core/) | 固定到指定提交的上游子模块，包含 Applet、协议和加密依赖 |
| [`deps/nrf5_sdk/`](deps/nrf5_sdk/) | 项目维护 SDK 的 CMake 集成文件，SDK 本体由开发者解压到该目录 |
| [`src/`](src/) | nRF52840 通用适配，包括 USB、Flash、计时、Admin 和加密接口 |
| [`boards/pca10059/`](boards/pca10059/) | PCA10059 的 GPIO、SDK 配置、加密配置和链接脚本 |
| [`cmake/versions.cmake`](cmake/versions.cmake) | 设备版本、协议兼容版本和 Nordic DFU 应用版本 |
| [`tools/`](tools/) · [`test-real/`](test-real/) | 证书生成和设备初始化工具，以及 Windows 实机测试脚本 |

项目平台代码的许可见 [LICENSE](LICENSE)。上游 Core 及 SDK 组件各自带有许可文件。
