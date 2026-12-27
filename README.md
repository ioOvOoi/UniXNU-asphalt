# UniXNU-asphalt

UniXNU macOS 27.3 (26C5035r, kernel 12377.121.6) for the **Lenovo Legion Y700 Gen 2 (TB320FC, "asphalt",
Qualcomm SM8475)**: a native XNU bring-up on the device tree platform, built entirely on Linux with the
framework's own toolchain. Status: **host-side complete through the UFS slice; nothing validated on hardware yet.**

## 电脑端检查

需要 Python 3.11 以上、`dtc`、C++17 编译器和两个本地源码目录。默认使用同级的 `UniXNU` 和 `UniXNU-sm8475-common`，提交号分别见 `upstream.lock.json` 和 `feeds.toml`。在本仓库根目录执行下列命令。检查不调用 ADB 或 fastboot。

```sh
python3 -B tests/Board.py
mkdir -p build
c++ -std=c++17 -Wall -Wextra -Werror package/AsphaltTouch/Contacts.cpp tests/Contacts.cpp -o build/Contacts
./build/Contacts
```

`tests/Board.py` 可用 `--unixnu DIR --soc DIR` 指定源码目录。它调用框架的配置合并、DTB 编译和 ADT 生成逻辑，检查存储目标、内存保留区、启动画面和崩溃日志区域。**只检验仓库的 12 GB 参考布局。** 16 GB 机器需另行核对实际 DRAM 分段、动态预留范围和 GOP 参数。不能按容量放大示例窗口。

`package/AsphaltTouch` 是未接入内核的手指报文解析代码。合成测试覆盖完整报告和前 65 字节的校验区、十点坐标、横屏方向和无效帧。它不包含 SPI 初始化、固件、中断、触控笔或 HID 注册。横屏转换只有在显示端采用相同方向时才适用。

- 感谢 [lenovo-basements 的设备树](https://github.com/lenovo-basements/lenovo-sm8475-mainline/blob/b6a791031316e9a15d1c683340974e847eea032b/arch/arm64/boot/dts/qcom/sm8475-lenovo-asphalt-row.dts#L483-L505)和 [NT36523N 驱动](https://github.com/lenovo-basements/lenovo-sm8475-mainline/blob/b6a791031316e9a15d1c683340974e847eea032b/drivers/input/touchscreen/novatek-nt36523n.c#L582-L629)提供触点格式、校验范围及像素边界依据。解析代码沿用 GPL-2.0-or-later。
- 感谢 [verssionhack 的 liuqin 触控实现](https://github.com/verssionhack/UniXNU-liuqin/blob/c0d93bc96330d21faa54bdce6990ed503453f043/scripts/liuqin-analysis/r103-input/LiuqinTouch.cpp#L141-L161)提供屏幕和指针旋转的对应关系。不要直接使用小米的事件地址、固件或屏幕尺寸。

## Slices

| image (`fastboot boot`, no partition is written) | what it adds | expected on screen |
|---|---|---|
| slice 0 `asphalt_macos_defconfig`, `NATIVE_UFS=n`, no storage | XNU at EL1: ArmDTPlatform + ArmCpu (GICv3/19.2 MHz timer/PSCI smc), vc-text console | kernel text → "no root" |
| slice 1 `asphalt_macos_defconfig` + storage closure (default) | `package/AsphaltSourceStorage` (from tb322fc): IOStorageFamily/APFS loaded from the kernelcache, inert RootAnchor | step markers → `root policy handoff authentication failed` |
| slice 2 `asphalt_macos_ufs_defconfig` (explicit opt-in) | `package/AsphaltUfs`: the SM8475 UFS transport (sheng → tb322fc driver, inherited DMA) + `native-ufs-probe=13` | **GCC/UFSHCI register survey, panic so it stays up** |

Boot arguments are baked into the payload (`EFI/UniXNU/unixnu.toml`); the UEFI menu has a 10 s timeout.

## Build (Linux, framework toolchain only)

```
scripts/build-linux.sh kernel            # or: DEFCONFIG=asphalt_macos_ufs_defconfig ASPHALT_UFS=1 scripts/build-linux.sh kernel
scripts/build-linux.sh firmware          # SILICIUM_UEFI.fd (Project Mu, liuqin's DarwinBoot tree)
scripts/build-linux.sh package           # payload.img; then "unixnu release" for boot.img
```
`unixnu fetch` resolves the soc module from GitHub at the pinned commit (`feeds.toml`); `upstream.lock.json`
pins the framework, XNU, the IPSW kernelcache and the UEFI tree.

### 构建前提

- 原始来源 `document97/uefi-liuqin` 已无法公开访问。锁文件改用 [hhyygg2009 的副本](https://github.com/hhyygg2009/d97-uefi-liuqin/tree/54cbe7dea749a61762dedd28a341bb9d6ecc1ba5)，保留提交 `54cbe7dea749a61762dedd28a341bb9d6ecc1ba5`。另一个[同提交副本](https://github.com/1696108518/uefi-liuqin-dsh/tree/54cbe7dea749a61762dedd28a341bb9d6ecc1ba5)的源码树也是 `511d260d48b34b6973811263c31797480b8f81ce`。请按提交号获取，两个默认分支都已分叉。
- 该提交只提供 Xiaomi 和 Nothing 平台。完整固件仍需额外的 `Resources/Configs/asphalt.toml` 和 `Platforms/Lenovo/asphaltPkg/`。构建脚本在处理固件前检查这两项。不要把其他设备的平台文件改名当作联想文件使用。
- 脚本不再指定作者的局域网代理。只有显式设置 `PROXY` 才会覆盖调用环境的代理变量。离线检查无需联网。

## What is device-specific, and why

- `dts/asphalt.dts`: the DT the kernel sees (ADT via `devicetree.generate()`), audited against the stock tree:
  PSCI smc, GICv3 GICD `0x17100000`/GICR `0x17180000`, 8 cpus (A510/A710/X2), DRAM `0x900000000`, ramoops excluded.
- `package/AsphaltUfs`, `NATIVE_UFS_SM8475`: the UFS clock/GDSC block is in GCC page `0x87000` on SM8475
  (`0x77000` on SM8550/SM8750), no `ufs_mem_phy_gdsc`; apps SMMU MMU-500 at `0x15000000`. Constants from Linux
  `gcc-sm8450.c` and the tablet's live tree; the slice-2 probe checks them on hardware.
- **存储边界**。默认配置包含存储框架，不编入 UFS 驱动。探测参数只有在显式启用该驱动时才生效。
  原来记录的 32 GiB 来自已重新分区的样机。原厂 Android 需要使用 `userdata`，本配置移除了该目标及其继承的系统镜像窗口。
  独立根卷的名称不代表设备上存在该卷，也不能据此判断某个分区可以覆盖。

See `docs/DEPENDENCIES.md` in the port workspace for every dependency's provenance.
