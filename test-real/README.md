# Windows 实机测试

以下脚本对应 `deps/canokey-core/test-real/` 中的五个通用实机测试。从仓库根目录在 PowerShell 中启动，使用已安装的 Windows Python 3.10+。

```powershell
python -m pip install -r .\tools\requirements.txt
python .\test-real\admin-reset.py --list-readers
python .\test-real\test-libfido2.py --list-devices
```

运行会修改设备的测试时，请使用**专用测试设备**。`--reader` 和 `--device` 接受上方命令列出的完整名称或路径。运行前关闭占用该设备的管理程序或其他智能卡客户端。

| 脚本 | 测试内容和前置条件 | 对设备的影响 |
| --- | --- | --- |
| `admin-reset.py` | 经 PC/SC 耗尽 Admin PIN 重试次数，跟随 LED 提示连续短按五次以确认重置，然后检查恢复的重试次数 | 清除整机保存的应用数据与设置 |
| `test-pass.py` | PASS 静态密码写入及短按、长按键盘回读。使用启用了 PASS 的固件和对应的 Windows 键盘布局，默认美式键盘 | 覆盖短按和长按两个槽位 |
| `test-piv.py` | PIV 的 PIN、PUK、管理密钥、RSA/ECC/25519 生成和导入、签名与解密/密钥协商、PKCS#15 和 PKCS#11、重置及填充对象。需要出厂状态的 PIV | 清除 PIV 数据，最后留下测试 PIN `654321`、测试密钥和对象 |
| `test-gpg.py` | Git Bash 里的 GnuPG 测试 OpenPGP 导入、卡上生成、签名及加解密。用 SSH agent 生成 SSHSIG 签名并验签，沿用上游对 secp256k1 的 SSH 跳过规则 | 多次重置 OpenPGP 应用，测试结束时清空相应槽位 |
| `test-libfido2.py` | 使用 libfido2 测试重置、PIN、8 个驻留凭据、名称更新、large blob 写入/读取/删除及随机顺序删除凭据。需要可用的 FIDO attestation | 清除现有 FIDO 凭据并设置新的测试 PIN |

PIV 需要支持 RSA3072、RSA4096、ED25519 和 X25519 的 [Yubico PIV Tool](https://developers.yubico.com/yubico-piv-tool/Releases/)，以及 [OpenSC](https://github.com/OpenSC/OpenSC/releases) 和 OpenSSL。脚本会搜索 `PATH` 和常见安装路径。可用 `--pkcs11-module` 指定 OpenSC 的 `opensc-pkcs11.dll`。Ed25519 签名和 X25519 协商使用 PC/SC 的 PIV `GENERAL AUTHENTICATE` 并在主机验证结果。

PIV 的卡上 RSA 密钥生成默认每个槽位最多等待 1800 秒，可用 `--rsa-keygen-timeout` 调整。脚本会显示正在生成的槽位和耗时。主机等待超时后，固件仍可能完成生成并写入槽位。重新运行整套 PIV 测试前要恢复 PIV 的出厂状态。

OpenPGP 默认使用 `C:\Program Files\Git\bin\bash.exe`。Git 安装在其他位置时，传入 `--git-bash`。脚本为本次运行启动独立的 GnuPG agent，使用临时密钥环和仅供测试的默认 PIN pinentry。

FIDO2 需要 [Windows 版 libfido2](https://developers.yubico.com/libfido2/Releases/)，把含 `fido2-token.exe`、`fido2-cred.exe`、`fido2-assert.exe` 及 DLL 的目录加到 `PATH`。使用原生 HID 时，从**管理员权限**的 Windows 终端枚举并运行，选择 CanoKey 的路径。按脚本提示重新插拔，在固件的 10 秒窗口内发送重置。Windows 版 libfido2 从控制台读 PIN，每次提示时输入同一个测试 PIN，并在设备提示时确认用户在场。

```powershell
$reader = '<--list-readers 输出的 CanoKey 完整名称>'
$device = '<--list-devices 输出中 CanoKey 的路径，截止到 vendor= 之前的冒号>'

python .\test-real\admin-reset.py --reader $reader --destructive
python .\test-real\test-pass.py --reader $reader --destructive
python .\test-real\test-piv.py --reader $reader --destructive
python .\test-real\test-gpg.py --reader $reader --destructive
python .\test-real\test-libfido2.py --device $device --destructive
```
