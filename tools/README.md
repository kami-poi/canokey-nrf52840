# CanoKey nRF52840 出厂初始化

从项目根目录运行。依赖为 Python、`cryptography` 和 `pyscard`。导入通过 USB CCID/PC/SC 完成。

```powershell
python -m pip install -r tools/requirements.txt
python tools/generate_certificates.py E:/private/canokey-4B000001 --serial 4B000001 --name 'Chan<<Tai<Man' --languages zhen --sex 9 --country HK --organization 'Example Lab'
python tools/initialize_device.py check E:/private/canokey-4B000001
python tools/initialize_device.py list
python tools/initialize_device.py provision E:/private/canokey-4B000001 --reader 'canokeys.org OpenPGP PIV OATH 0' --factory-credentials
```

## 证书包

- 每台设备指定一个唯一的四字节序列号，以八位十六进制输入。`device.json` 记录序列号、OpenPGP 资料和目标证书槽。姓名最多 39 个 UTF-8 字节，语言可拼接一至四个两字母代码。性别代码 `0` 为未知，`1` 为男性，`2` 为女性，`9` 为不适用（固件默认值）。
- FIDO 证书是带对应 AAGUID 扩展的 DER X.509。FIDO 和 PIV `F9` 私钥各自使用 P-256，导入时编码成 32 字节大端标量。PIV `F9` 证书可作为中间 CA，为设备内生成的 PIV 槽密钥签发证明。
- OpenPGP Cardholder 证书上限为 1152 字节，默认导入 `AUT`，可用 `--openpgp-slot sig|dec|aut` 选择。传入 `--openpgp-public-key path/to/public.pem` 可以用已有的 PEM 公钥签发证书。省略该参数时会生成一把独立的 P-256 密钥，并另外保存其加密私钥。导入程序只写 OpenPGP 证书与持卡人资料，若要用该证书做认证，需要另外在对应槽中配置匹配的密钥。
- 全部证书在 UTC `2099-12-31 23:59:59` 到期。`local-ca.pem` 是验证用的本地根证书，根私钥不落盘。生成的私钥以加密 PKCS#8 PEM 保存，目录和口令应保存在受控位置。

## 写入设备

使用 `ENABLE_DEBUG_OUTPUT=OFF` 构建的固件，导入前关闭占用读卡器的管理程序。只有设备凭据仍为出厂值时才使用 `--factory-credentials`。省略它时，程序会在终端隐藏输入 Admin PIN、OpenPGP PW3 和 PIV AES-192 管理密钥。

导入前会验证证书、AAGUID、私钥匹配和当前序列号。若设备已有不同的 OpenPGP 或 PIV 材料，需要明确指定 `--replace`。FIDO Attestation 每次导入都会重写，并将 CTAP 的 SM2 标识恢复为固件默认值。最后写入可读的四字节 Admin SN，芯片硬件序列号独立保留。

程序会读回 SN、OpenPGP 资料和证书、PIV `F9` 证书及公钥。FIDO 导入通过两条 Admin 写命令的返回状态确认。各 applet 独立写入，若中断，请重新插拔设备后用同一证书包重试。若某个证书只写入了一部分，需要加 `--replace`。
