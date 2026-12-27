# UniXNU-asphalt

UniXNU macOS 27.3 (26C5035r, kernel 12377.121.6) for the **Lenovo Legion Y700 Gen 2 (TB320FC, "asphalt",
Qualcomm SM8475)**: a native XNU bring-up on the device tree platform, built entirely on Linux with the
framework's own toolchain. Status: **host-side complete through the UFS slice; nothing validated on hardware yet.**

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
