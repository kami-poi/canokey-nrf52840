# 配置开发环境

以下命令从 Windows PowerShell 的仓库根目录运行。CLion 可使用同一套 CMake 工程和 Arm 工具链。

## 获取依赖

1. 安装 Git，进入本项目的工作区，按仓库记录的提交初始化 Core 及其嵌套依赖。

   ```powershell
   git submodule update --init --recursive
   git submodule status --recursive
   ```

2. 下载 **nRF5 SDK 17.1.1**。将压缩包内 SDK 根目录的内容解压到 `deps/nrf5_sdk/`，使 `license.txt`、`components/`、`external/`、`modules/` 与项目自带的 `nRF5_SDK.cmake` 同级。CMake 用该目录里的预编译 CryptoCell 310 hard-float 库和 SDK 源码。 [Nordic SDK 下载](https://www.nordicsemi.com/Products/Development-software/nRF5-SDK/Download) · [SDK 集成配置](../deps/nrf5_sdk/nRF5_SDK.cmake)

3. 安装 Arm Toolchain for Embedded（ATfE）。已验证版本为 `23.1.0`，下文以 `F:/ATfE` 为例。该目录的 `bin/` 应包含 `clang.exe`、`ld.lld.exe` 和 `llvm-objcopy.exe`。固件使用 C23，目标为 `arm-none-eabi`、Cortex-M4、Thumb 和 hard-float。 [Arm 工具链发布页](https://github.com/arm/arm-toolchain/releases) · [工具链配置](../toolchain.cmake)

4. 安装 Python。以下用 Python 3.12 创建环境。Jinja2 和 jsonschema 用于构建时生成 TF-PSA-Crypto 源码。`tools/requirements.txt` 中的依赖供出厂初始化和 PC/SC 工具使用。

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install jinja2 jsonschema
   .\.venv\Scripts\python.exe -m pip install -r tools/requirements.txt
   ```

5. 准备 **CMake 4.4 或更高版本**和 Ninja。可直接在 CLion 工具链中使用随 IDE 提供的版本，检查其 CMake 版本满足要求。从 PowerShell 构建时，将两者所在的目录加入 `PATH`，并用 `cmake --version` 和 `ninja --version` 确认。

6. 使用 PCA10059 USB DFU 时，安装 Nordic nRF Util，将 `nrfutil.exe` 所在目录加入 `PATH`。对模块化版本，安装 `nrf5sdk-tools` 并检查 CMake 调用的打包命令可用。 [nRF Util 安装说明](https://docs.nordicsemi.com/r/bundle/nrfutil/page/guides/installing.html) · [安装命令模块](https://docs.nordicsemi.com/r/bundle/nrfutil/page/guides/installing_commands.html/installing-latest-commands)

   ```powershell
   nrfutil install nrf5sdk-tools
   nrfutil pkg generate --help
   nrfutil nrf5sdk-tools dfu usb-serial --help
   ```

   运行依赖 `nrfjprog` 的旧版调试器命令时，按 Nordic 说明安装 nRF Command Line Tools 并将其加入 `PATH`。 [nrf5sdk-tools 模块要求](https://docs.nordicsemi.com/r/bundle/nrfutil/page/nrfutil-nrf5sdk-tools/nrfutil-nrf5sdk-tools.html/command-prerequisites)

## 用 CLion 加载项目

1. 打开包含顶层 `CMakeLists.txt` 的仓库根目录。在 **Settings → Build, Execution, Deployment → Toolchains** 添加名为 `ATfE` 的本地工具链，使用可用的 CMake 和 Ninja，将 C 编译器设为 `F:/ATfE/bin/clang.exe`。若需要填写 C++ 编译器，选择同一套工具链的 `clang++.exe`。 [CLion Toolchains](https://www.jetbrains.com/help/clion/how-to-create-toolchain-in-clion.html)
2. 在同一设置类别的 **CMake** 页面添加 `Debug-ATfE` 和 `MinSizeRel-ATfE`，分别选择 `Debug` 和 `MinSizeRel`。都使用 `ATfE` 工具链和 `Ninja` 生成器，构建目录分别设为 `cmake-build-debug-atfe` 和 `cmake-build-minsizerel-atfe`。 [CLion CMake profiles](https://www.jetbrains.com/help/clion/cmake-profile.html)
3. 在两个配置的 **CMake options** 输入下面的参数。将 `E:/canokey` 换成仓库的实际绝对路径。包含空格的参数值加双引号。

   ```text
   -DCMAKE_TOOLCHAIN_FILE=toolchain.cmake
   -DBOARD=pca10059
   -DCMAKE_ASM_COMPILER=F:/ATfE/bin/clang.exe
   -DPYTHON_EXE=E:/canokey/.venv/Scripts/python.exe
   -DPython3_EXECUTABLE=E:/canokey/.venv/Scripts/python.exe
   ```

4. 重新加载 CMake，选择 `canokey-nrf52840` 目标并执行 **Build**。发布构建选择 `MinSizeRel-ATfE`。如果 CLion 找不到 `nrfutil`，可在配置中加 `-DNRFUTIL_EXECUTABLE=<nrfutil.exe 的完整路径>` 后重新加载。更换编译器或目标板时，使用新的构建目录以便重新解析板级和加密配置。

命令行构建、产物检查和刷写见 [构建、刷写与升级](firmware.md)。

## 更新 CanoKey Core

普通构建使用仓库固定的 Core 提交。需要主动升级时，先检查子模块工作区，再选择准备验证的上游 tag 或提交。在仓库根目录执行以下命令，将占位值换成目标版本。

```powershell
$coreRef = '<上游 tag 或 commit>'
git -C deps/canokey-core status --short
git -C deps/canokey-core fetch --tags origin
git -C deps/canokey-core checkout --detach $coreRef
git -C deps/canokey-core submodule update --init --recursive
```

重新构建后，复核上游的 API 和存储格式变化，特别是 CMake 中覆盖的加密入口和用于生成版本头文件的字段。用测试板验证 USB、管理接口和所需 Applet，通过后提交主仓库中的 `deps/canokey-core` 子模块指针。平台适配留在 `src/`、`boards/` 和 CMake 配置中。 [加密入口覆盖](../CMakeLists.txt) · [Windows 实机测试](../test-real/README.md) · [升级与存储兼容](firmware.md#固件升级与密钥保留)
