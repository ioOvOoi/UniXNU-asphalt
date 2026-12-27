# UniXNU-asphalt

联想拯救者 Y700 二代（TB320FC，asphalt，SM8475）的原生 macOS 27.3 移植，目标版本 26C5035r，XNU 12377.121.6。原作者报告已在电脑端构建到 UFS 寄存器探测阶段。**本分支仅在电脑验证，未在 Y700 上启动 XNU 或 macOS 桌面。**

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

### 国行启动容器

[联想 CN350 升级包](https://ota-cdn.lenovo.com/firmware/20255611236694-7018.zip)对应 TB320FC_CN_OPEN_USER_Q00031.0_V_ZUI_17.0.350_ST_250418。原厂清单中 boot 和 vendor_boot 各为 100663296 字节，boot 头为 v4、4096 字节页、版本字段 13.0.0、补丁字段 2025-02。Android 用户界面显示的 15 和 ZUXOS 1.1.350 与这些头字段含义不同。仅匹配字段不等于原厂签名或可启动。

[上游的构建记录](https://github.com/epiloguess/UniXNU-asphalt/commit/7b85c42051a65b7f7637fcc15ba82cb383626a03)给出 170934272 字节，超过这个容量。本配置保留 160 MiB 逻辑 FAT 卷，启用框架的分块压缩，并让框架在发布前检查**整个**启动容器。压缩后仍可能超限。固件需要能定位压缩卷起点的 UniXNURamDiskDxe。若 ABL 拼接了厂商 ramdisk，不能假定载荷从 initrd 的第一个字节开始。

[paijipao123 的 12 GB 样机记录](https://github.com/paijipao123/y700-macos-asphalt/blob/e675d3fa15233dae4444eef743b201ce8841d438/README.md)报告了压缩载荷和早期内核入口，未公开对应平台包或可用系统盘。参考 [ting-aaa 的 16 GB 国行运行时内存记录](https://github.com/ting-aaa/y700-linux-os/blob/112398c568bf683baaf52a4cd4fb6c790af0a958/reference/y700-linux/vendor-build-20261025/runtime-fdt-memory-semantics-v1/memory.json)时，须另核实启动时填入的内存和动态预留区。这里保留的 12 GB 参考树不能直接用于 16 GB 设备。

分块压缩测试使用合成数据、最小设备树和占位 FD，临时输出随测试删除。另需 Clang、llvm-nm、llvm-objcopy 和 Mu BaseTools 的 TianoCompress，均放入 PATH。将下列参数指向锁定的框架和固件源码根目录。

```sh
python3 -B tests/BootImage.py --unixnu ../UniXNU --uefi ../d97-uefi-liuqin
```

测试用非零 FD 地址 0xA7100000，检查原版 BootShim 写出的 ARM64 头字段、解压后内容和超限时对上次输出的保护。原版将 FD 绝对地址写入 text_offset。[同型 12 GB 实机记录](https://github.com/paijipao123/y700-macos-asphalt/blob/e675d3fa15233dae4444eef743b201ce8841d438/docs/DEBUG-LOG.md)报告了该字段在联想 ABL 上的装载问题。此测试只检查打包行为，未验证固件实际装载或发现压缩卷。合成数据中的空白部分容易压缩，无法预测真实内核和驱动的体积。

### 国行实验平台

本分支在电脑上生成、编译并解析 TB320FC_PRC 的 UEFI 固件卷。当前目标是验证引导交接。**不要把固件卷写入平板。** 它没有安卓启动容器、Apple 系统或可挂载的根卷，也没有通过联想实机启动验证。

1. 准备 [锁定的 Mu-Silicium 源码](https://github.com/hhyygg2009/d97-uefi-liuqin/tree/54cbe7dea749a61762dedd28a341bb9d6ecc1ba5) 和 [Device-Binaries 的 INF 描述](https://github.com/Project-Silicium/Device-Binaries/tree/a1501e0c2e642d6ac0d8f52c85af2a67b75a7799/pong)。只使用后者的文本模板。所有厂商程序、依赖关系和 RAW 文件取自本地国行固件。
2. 在 Git 目录外准备经原厂签名验证、完整解出的 CN350 `uefi.img`、`vendor_boot.img` 和 `dtbo.img`。确认版本和来源，脚本本身只检查已知文件摘要。
3. 框架使用 [基于 f383c9fa 的交接修复](https://github.com/ioOvOoi/UniXNU/commit/cbac8c1996bf73461690de8e20d7037baba504a5)。保留上游锁定记录便于核对差异。直接使用未修复的版本会缺少前缀设置，也不会识别 `boot_shim.text_offset`。
4. 在独立构建目录生成覆盖层。示例假设当前目录为本设备仓库，`../d97-uefi-liuqin/Binaries/pong` 中已放好锁定版 INF。原厂文件、覆盖层、固件卷和清单均须留在本地。

```sh
python3 -I -B scripts/PrepareFirmware.py --uefi ../d97-uefi-liuqin --stock ../CN350/uefi.img --output ../Overlay
python3 -I -B tests/CN350.py --stock-dir ../CN350
python3 -I -B tests/BootImage.py --unixnu ../AsphaltFramework --uefi ../d97-uefi-liuqin --check-zero-offset
```

用覆盖层中的 `Binaries/asphalt`、`Platforms/Lenovo/asphaltPkg`、`Resources/Configs/asphalt.toml` 补充一次性的 Mu-Silicium 构建树。`board.toml` 指定 DSC、搜索路径和补丁。固件构建需锁定的 Mu 子模块、Clang、LLVM、EDK II BaseTools、DarwinBoot 和该框架的 `package`。以上脚本仅准备并核验输入。编译后，可继续从最终 DEBUG 固件卷读取 FFS，逐个比较联想模块内容。

```sh
python3 -I -B tests/CN350.py --stock-dir ../CN350 --uefi ../d97-uefi-liuqin \
  --fd ../Build/asphaltPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd --manifest ../Overlay/Binaries/asphalt/manifest.json
```

国行固件的 UEFI FD 窗口为 `0xA7000000 + 4 MiB`。保留低 1 MiB，实验卷占其余 3 MiB。保留 CPU 向量、内核区、显示区和设备树中的 QTEE 区。Mu 缺少厂商的动态预留枚举，四处动态项暂按静态保留。此处的低地址表不能确定供 XNU 使用的高地址连续内存。

- 面板为 NT36523N，使用 SimpleFb，宽高为 1600 × 2560。实际 GOP 行跨度、颜色顺序及亮屏均未验证。
- 保留 Fat、DiskIo 和 Partition 等内存盘依赖。实验卷排除实体 UFS、SD、USB 大容量存储、SPMI、PMIC 和按键模块。这个选择不构成任何真机无写入保证。
- [ARM64 Image 约定](https://docs.kernel.org/arch/arm64/booting.html)区分相对装载偏移和固件拷贝目的地址。本板的候选偏移为零。依据 [Android 的厂商内存盘交接说明](https://source.android.com/docs/core/architecture/partitions/vendor-boot-partitions)，只在起点或原厂 v4 头给出的前缀末端查找压缩卷。CN350 的单段前缀为 10829118 字节。实际 ABL 给出的地址和长度还未观测。
- 感谢 [liuqinPkg 的 SM8475 平台和原厂模块导入工具](https://github.com/hhyygg2009/d97-uefi-liuqin/tree/54cbe7dea749a61762dedd28a341bb9d6ecc1ba5/Platforms/Xiaomi/liuqinPkg)、[Project Silicium](https://github.com/Project-Silicium/Device-Binaries) 的 INF 格式和 [paijipao123](https://github.com/paijipao123/y700-macos-asphalt) 公布的早期启动问题记录。本工具从锁定源码派生实验平台并保留原文件的许可声明。

### 构建前提

- 原始来源 `document97/uefi-liuqin` 已无法公开访问。锁文件改用 [hhyygg2009 的副本](https://github.com/hhyygg2009/d97-uefi-liuqin/tree/54cbe7dea749a61762dedd28a341bb9d6ecc1ba5)，保留提交 `54cbe7dea749a61762dedd28a341bb9d6ecc1ba5`。另一个[同提交副本](https://github.com/1696108518/uefi-liuqin-dsh/tree/54cbe7dea749a61762dedd28a341bb9d6ecc1ba5)的源码树也是 `511d260d48b34b6973811263c31797480b8f81ce`。请按提交号获取，两个默认分支都已分叉。
- 该提交只提供 Xiaomi 和 Nothing 平台。构建前须用国行生成器补齐联想配置和平台目录。不要直接使用其他机型的启动镜像。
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
