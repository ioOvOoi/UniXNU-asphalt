# UniXNU-asphalt

联想拯救者 Y700 二代（TB320FC，asphalt，SM8475）的原生 macOS 27.3 移植，目标版本 26C5035r，XNU 12377.121.6。原作者报告已在电脑端构建到 UFS 寄存器探测阶段。**本分支只验证了部分主机步骤，尚无本机型的引导或桌面实测。**

本分支基于 [epiloguess/UniXNU-asphalt](https://github.com/epiloguess/UniXNU-asphalt)，沿用上游署名与许可。根目录的 [LICENSE](LICENSE) 保留早期 UniXNU-piano 项目的说明，其提及的 NOTICE.md 未随 asphalt 上游提供。各子目录和源文件的具体许可仍以相应 LICENSE 或 SPDX 标注为准。

## 电脑端检查

需要 Python 3.11 以上、`dtc`、C++17 编译器、OpenSSL 开发文件和两个本地源码目录。默认使用同级的 `UniXNU` 和 `UniXNU-sm8475-common`，提交号分别见 `upstream.lock.json` 和 `feeds.toml`。在本仓库根目录执行下列命令。检查不调用 ADB 或 fastboot。

```sh
python3 -B tests/Board.py
mkdir -p build
c++ -std=c++17 -Wall -Wextra -Werror package/AsphaltTouch/Contacts.cpp tests/Contacts.cpp -o build/Contacts
./build/Contacts
c++ -std=c++17 -Wall -Wextra -Werror tests/Storage.cpp -lcrypto -o build/Storage
./build/Storage
```

`tests/Board.py` 可用 `--unixnu DIR --soc DIR` 指定源码目录。它调用框架的配置合并、DTB 编译和 ADT 生成逻辑，核对两套存储配置、固件预检生成的 DTB、内存保留区、启动画面和崩溃日志区域。**只检验仓库的 12 GB 参考布局。** 16 GB 机器需另行核对实际 DRAM 分段、动态预留范围和 GOP 参数。不能按容量放大示例窗口。

`package/AsphaltTouch` 是未接入内核的手指报文解析代码。合成测试覆盖完整报告和前 65 字节的校验区、十点坐标、横屏方向和无效帧。它不包含 SPI 初始化、固件、中断、触控笔或 HID 注册。横屏转换只有在显示端采用相同方向时才适用。

- 感谢 [lenovo-basements 的设备树](https://github.com/lenovo-basements/lenovo-sm8475-mainline/blob/b6a791031316e9a15d1c683340974e847eea032b/arch/arm64/boot/dts/qcom/sm8475-lenovo-asphalt-row.dts#L483-L505)和 [NT36523N 驱动](https://github.com/lenovo-basements/lenovo-sm8475-mainline/blob/b6a791031316e9a15d1c683340974e847eea032b/drivers/input/touchscreen/novatek-nt36523n.c#L582-L629)提供触点格式、校验范围及像素边界依据。解析代码沿用 GPL-2.0-or-later。
- 感谢 [verssionhack 的 liuqin 触控实现](https://github.com/verssionhack/UniXNU-liuqin/blob/c0d93bc96330d21faa54bdce6990ed503453f043/scripts/liuqin-analysis/r103-input/LiuqinTouch.cpp#L141-L161)提供屏幕和指针旋转的对应关系。不要直接使用小米的事件地址、固件或屏幕尺寸。

`tests/Storage.cpp` 调用驱动中的 GPT 解析代码，所有扇区仅存在于内存中。它检查独立根卷、同名前缀、分区重叠和重名，确认默认查找不会把第 15 项的 `userdata` 当作根卷。显式选择 `userdata` 时解析器会在请求任何扇区前拒绝。测试不覆盖 DMA、块设备读写或真实 GPT。

## 内核配置和构建入口

| 配置 | 编入的存储组件 | 未经真机验证的预期行为 |
|---|---|---|
| `asphalt_macos_defconfig`（默认） | 存储框架，不编入板级 UFS 驱动 | 若只有编译占位数据，无法通过根卷策略验证 |
| `asphalt_macos_ufs_defconfig`（显式选择） | 另加 SM8475 UFS 驱动 | 预设 `native-ufs-probe=13` 读取 GCC 和 UFSHCI 寄存器后主动停止 |

探测模式仅描述当前参数选中的分支。完整驱动还包含写操作。**不要据此把任一镜像视作安全的临时启动镜像。**

Linux 构建入口需要框架工具链、flock 和已准备的依赖。同一个输出根目录只允许一个本脚本实例执行。`SRC` 指向含 `UniXNU` 的目录，`ASPHALT_SOC` 默认指向本仓库同级的 `UniXNU-sm8475-common`。可用 `UEFI` 指向包含联想平台文件的 Mu 工作树。`kernel` 会调用原有的 Linux 适配脚本修改框架工作树，请用独立副本。

```sh
scripts/build-linux.sh kernel
scripts/build-linux.sh firmware
scripts/build-linux.sh package
```

各次调用都要使用相同的 `DEFCONFIG`。脚本将设备和本地 SoC 路径传给每个步骤。不一致的 `ASPHALT_UFS` 环境变量会导致构建退出。`package` 编译 EDK II 组件，`all` 依次运行以上三步。两者均不生成 `payload.img` 或 `boot.img`。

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

依赖的来源及锁定版本见 [upstream.lock.json](upstream.lock.json) 和 [feeds.toml](feeds.toml)。
