# 构建、刷写与升级

本文以保留出厂 Nordic MBR 和 USB bootloader 的 nRF52840 Dongle（PCA10059）为目标。其他板子的应用地址、数据区和刷写方式见 [新增开发板](boards.md)。 [Nordic Dongle 编程指南](https://devzone.nordicsemi.com/guides/short-range-guides/b/getting-started/posts/nrf52840-dongle-programming-tutorial)

## 构建与打包

在 CLion 中选择 `MinSizeRel-ATfE` 并构建 `canokey-nrf52840`。在 PowerShell 中可运行以下等价命令。先按 [开发环境指南](development.md) 安装 SDK、Python 依赖及 nRF Util，并使 `cmake`、`ninja` 和 `nrfutil` 可从终端调用。

```powershell
$atfe = 'F:/ATfE'
$venvPython = (Resolve-Path .\.venv\Scripts\python.exe).Path -replace '\\', '/'
$build = 'cmake-build-minsizerel-atfe'

cmake -S . -B $build -G Ninja `
  -DCMAKE_BUILD_TYPE=MinSizeRel -DBOARD=pca10059 `
  '-DCMAKE_TOOLCHAIN_FILE=toolchain.cmake' `
  "-DCMAKE_C_COMPILER=$atfe/bin/clang.exe" `
  "-DCMAKE_ASM_COMPILER=$atfe/bin/clang.exe" `
  "-DPYTHON_EXE=$venvPython" "-DPython3_EXECUTABLE=$venvPython"

cmake --build $build --target canokey-nrf52840 --parallel 8
```

| 构建目录中的文件 | 用途 |
| --- | --- |
| `canokey-nrf52840.elf` | 固件和符号，用于调试、检查段地址或支持 ELF 的 SWD 工具 |
| `canokey-nrf52840.map` | 链接地址、段和符号占用 |
| `canokey-nrf52840.hex` | 带 Flash 地址的应用镜像，供打包或编程器使用 |
| `canokey-nrf52840-dfu.zip` | 出厂 Nordic USB bootloader 可接收的 application-only 更新包 |

PCA10059 构建在 CMake 检测到 `nrfutil pkg generate` 时自动生成 ZIP。出现 `Skipping PCA10059 DFU package` 时，先运行 `nrfutil pkg generate --help`，再检查 CLion 或终端的 `PATH`，必要时设置 `NRFUTIL_EXECUTABLE` 并重新配置、构建。已有 HEX 时也可以手动打包。下面的 `1` 对应当前的 `NRF5_DFU_APPLICATION_VERSION`，实际发布时以项目版本配置为准。 [打包规则](../CMakeLists.txt) · [版本配置](../cmake/versions.cmake) · [Nordic 打包命令](https://docs.nordicsemi.com/r/bundle/nrfutil/page/nrfutil-nrf5sdk-tools/nrfutil-nrf5sdk-tools-pkg.html/basic-usage?contentId=OjaoDDwEVM8Pu4NQzSvaUA)

```powershell
nrfutil nrf5sdk-tools pkg generate --hw-version 52 --sd-req 0x00 `
  --application-version 1 --application "$build/canokey-nrf52840.hex" `
  "$build/canokey-nrf52840-dfu.zip"

nrfutil nrf5sdk-tools pkg display "$build/canokey-nrf52840-dfu.zip"
```

打包参数 `--sd-req 0x00` 用于无需 SoftDevice 的应用。项目的默认包采用出厂 USB bootloader 的无签名流程，只从可确认来源取得和使用这些镜像。使用自定义 bootloader 时，按其签名和版本策略打包。

### 记录发布版本和布局

版本集中维护在 [cmake/versions.cmake](../cmake/versions.cmake)。`CANOKEY_ADMIN_FIRMWARE_VERSION` 同时用于 CMake 项目版本和 Admin 查询。`CANOKEY_CTAPHID_DEVICE_VERSION`、`CANOKEY_FIDO_FIRMWARE_VERSION`、`CANOKEY_USB_BCD_DEVICE` 分别供 CTAPHID INIT、FIDO GetInfo 和 USB 描述符使用。PIV / OATH 的版本用于对应 Applet 的客户端兼容。Nordic DFU 应用版本 `NRF5_DFU_APPLICATION_VERSION` 单独维护，按目标 bootloader 的版本策略设置。

PCA10059 当前 Flash 布局如下。区间包含起点，结束地址属于下一段。 [板级链接脚本](../boards/pca10059/nrf52840.ld) · [Nordic Dongle 内存布局](https://devzone.nordicsemi.com/guides/short-range-guides/b/getting-started/posts/nrf52840-dongle-programming-tutorial)

| 起点 | 结束 | 大小 | 用途 |
| --- | --- | --- | --- |
| `0x00000` | `0x01000` | 4 KiB | Nordic MBR |
| `0x01000` | `0xA0000` | 636 KiB | 应用镜像的可用分区 |
| `0xA0000` | `0xDE000` | 248 KiB | LittleFS，62 个 4 KiB 页 |
| `0xDE000` | `0xE0000` | 8 KiB | 两个配置页 |
| `0xE0000` | `0x100000` | 128 KiB | USB bootloader 及保留页 |

用 `llvm-readelf` 检查 ELF 中带有文件内容的 Flash `LOAD` 段及其物理地址，包括 RAM 初始化数据在 Flash 上的副本。用 `llvm-nm` 核对存储符号。应用镜像的字节数见 `pkg display` 输出的 `app_size`，也可查看包内应用 `.bin` 的大小。

```powershell
& "$atfe/bin/llvm-readelf.exe" -lW "$build/canokey-nrf52840.elf"
& "$atfe/bin/llvm-nm.exe" -n "$build/canokey-nrf52840.elf" |
  Select-String '__lfs_begin|__lfs_end|__config_begin'
```

## 首次刷写 PCA10059

1. 接入保留出厂 bootloader 的 Dongle，短按侧边的 **RESET** 按键。红灯开始呼吸时，在设备管理器的 **端口（COM 和 LPT）** 中查看 `nRF52 SDFU USB` 对应的端口。正面的用户按键用来确认固件操作，进入 DFU 使用侧边 RESET。 [Nordic Dongle 编程指南](https://devzone.nordicsemi.com/guides/short-range-guides/b/getting-started/posts/nrf52840-dongle-programming-tutorial)
2. 将下例的 `COM3` 换成刚查到的端口，写入应用 ZIP。等待 `Device programmed` 后，由 Dongle 重启并重新枚举为 CanoKey USB 设备。 [Nordic USB DFU 命令](https://docs.nordicsemi.com/r/bundle/nrfutil/page/nrfutil-nrf5sdk-tools/nrfutil-nrf5sdk-tools-dfu.html/dfu-over-a-serial-usb-connection?contentId=AydAc37zsTAAGfapy5WR1A)

   ```powershell
   $dfuPort = 'COM3'
   nrfutil nrf5sdk-tools dfu usb-serial `
     --package "$build/canokey-nrf52840-dfu.zip" --port $dfuPort --baud-rate 115200
   ```

3. 在管理程序查看设备版本和存储容量。当前布局的 LittleFS 总容量应为 **248 KiB**。命令行可运行 `.\.venv\Scripts\python.exe tools/initialize_device.py list` 查看 PC/SC 读卡器。需要注入出厂材料时，按 [出厂初始化指南](../tools/README.md) 生成并导入设备证书包。

如果处于 DFU 模式却没有串口，先确认红灯和 USB 数据连接，再在设备管理器检查驱动枚举。如果设备使用了其他 bootloader 或已经清除了 MBR，请按该板的引导链用 SWD 恢复。PCA10059 使用 SWD 时需匹配目标电压，并保留板级 UICR 设置。 [Nordic 外部调试器与 bootloader 恢复](https://devzone.nordicsemi.com/guides/short-range-guides/b/getting-started/posts/nrf52840-dongle-programming-tutorial)

## 固件升级与密钥保留

### 使用同一存储布局升级

1. 核对新旧固件的 LittleFS 起点、终点、块大小、配置页地址和格式。应用镜像及 DFU 的擦写范围应位于持久数据区之外。核对目标板实际使用的 bootloader 更新方式，尤其是是否会为双 bank 更新在应用后方写入临时镜像。
2. 在专用测试板上，先用旧固件记录 Admin SN、已用容量和 OpenPGP 指纹，注册一个测试 Passkey，并保存可用的 PIV 测试证书或公钥。为正式设备准备备用登录方式，并保留原有的证书包及离线备份。
3. 按 [首次刷写](#首次刷写-pca10059) 的 USB DFU 命令直接写入新版本的 application-only ZIP。写入后继续使用设备现有数据。
4. 重启后确认显示新固件版本，检查原 SN 和 OpenPGP 指纹仍一致。用旧 Passkey 完成一次登录，执行一次 OpenPGP 签名或解密，并使用旧 PIV 测试密钥完成签名或认证。确认操作成功后，再将同一升级用于正式设备。

应用链接脚本约束的是应用镜像。实际擦写边界由 bootloader 决定。作为参考，SDK 的 PCA10059 Open Bootloader 示例启用单 bank 应用更新，且只用 `NRF_DFU_APP_DATA_AREA_SIZE` 明确保留末尾 12 KiB。该值来自 SDK 示例，不能作为设备上整个 256 KiB `STORAGE` 的保留保证。项目当前已经验证 248 KiB 布局能启动和被管理接口读取，同布局升级的旧凭据保留仍需按上述流程实机验证。 [Nordic Bootloader 内存布局](https://docs.nordicsemi.com/r/bundle/nrf5_sdk_v17.1.0/page/lib_bootloader.html?section=lib_bootloader_memory) · [板级链接脚本](../boards/pca10059/nrf52840.ld)

### 存储布局或格式发生变化

移动 LittleFS 起点、修改块数或改变磁盘格式时，先为已有设备准备并验证迁移，或者执行清空后重新初始化。当前启动逻辑仅在挂载返回 `LFS_ERR_CORRUPT` 且整个 LittleFS 区已擦除时自动格式化。旧布局的数据可能使新布局无法挂载。 [存储初始化](../src/storage.c) · [LittleFS 块数检查](../deps/canokey-core/littlefs/lfs.c)

例如从 **120 KiB** 版本切换到 **248 KiB** 版本时，LittleFS 起点从 `0xC0000` 移到了 `0xA0000`。若选择清空，先保留可恢复的材料，并确认备用登录方式可用。使用板子支持的定向擦除方式擦除并校验 `0xA0000`–`0xDFFFF`，之后再刷写新应用并初始化。这个范围内的原有凭据、私钥和两个配置页都会被清除。加密数据应在擦除前解密或迁移，登录凭据可用备用登录方式重新注册。全片擦除会连同 MBR 和 bootloader 一起清除，适用于另行规划了引导链恢复的场景。

如果升级后 USB 能枚举但 Applet 无法访问，先核对新旧布局和镜像目标，再检查读卡器是否被其他程序占用。在持久数据格式仍兼容且 bootloader 允许回退的情况下，可测试刷回对应的旧应用包。
