#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""用本地 UniXNU 和 SM8475 仓库离线检查板级配置，不生成镜像或访问设备。"""
import argparse
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

DEVICE = Path(__file__).resolve().parents[1]


def check_memory(dt, root, board):
    reserved = next(n for n in root.children if n.name == "reserved-memory")
    ranges = []
    for entry in reserved.children:
        if "no-map" not in entry.properties:
            raise SystemExit(f"{entry.name} 缺少 no-map")
        for base, length in dt.registers(entry):
            if not length:
                raise SystemExit(f"{entry.name} 的预留区长度为零")
            ranges.append((base, base + length, entry.name))

    # 这是已公开的 12 GB 参考布局。逐段合并，防止消除重叠时漏掉原来保留的地址。
    merged = []
    for start, end, name in sorted(ranges):
        if merged and start < merged[-1][1]:
            raise SystemExit(f"{name} 与已有预留区重叠，起点 {start:#x}")
        if merged and start == merged[-1][1]:
            merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    if merged != [
        (0x80000000, 0xea000000), (0xed900000, 0x100000000),
        (0x800000000, 0x839900000), (0x840000000, 0x900000000),
        (0xa7ce00000, 0xa7d000000),
    ]:
        raise SystemExit(f"参考布局的预留范围发生变化 {merged}")

    memory = next(n for n in root.children if n.strings("device_type") == ["memory"])
    [(base, size)] = dt.registers(memory)
    owned = int(board["payload"]["adt"]["owned_memory_size"], 0)
    if base != 0x900000000 or base + size != 0xa7ce00000 or owned > size:
        raise SystemExit("XNU 内存窗口与参考布局不符")
    for name, expected in (("framebuffer", (0xb8000000, 0x2b00000)), ("ramoops", (0xa7ce00000, 0x200000))):
        region = next(n for n in reserved.children if n.name.startswith(name + "@"))
        if dt.registers(region) != [expected]:
            raise SystemExit(f"{name} 地址或大小发生变化")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unixnu", type=Path, default=DEVICE.parent / "UniXNU")
    parser.add_argument("--soc", type=Path, default=DEVICE.parent / "UniXNU-sm8475-common")
    args = parser.parse_args()
    sys.path.insert(0, str(args.unixnu.resolve() / "scripts"))
    from unixnu import cli, config, devicetree as dt, userdata
    from unixnu.util import Error

    storage = DEVICE / "scripts/build-asphalt-source-storage.py"
    ufs_enabled = runpy.run_path(str(storage))["ufs_enabled"]
    commented = config.parse_config('# -DXNU_ASPHALT_UFS=1\nCONFIG_XNU_EXTRA_CFLAGS="-DXNU_ASPHALT_UFS=10"')
    if ufs_enabled(commented, None):
        raise SystemExit("误把注释或部分参数当作 UFS 开关")

    with tempfile.TemporaryDirectory() as out:
        # 使用本地模块，在同一输出根目录中先选 UFS 再切回默认配置。
        common = ["-D", str(DEVICE), "--out", out, "--local-module", f"soc:sm8475={args.soc.resolve()}"]

        def context(*command):
            return config.Context(cli.parser().parse_args([*command, *common]))

        initial = context("status")
        if initial.name != "asphalt" or initial.board["board"]["os_profile"] != "macos-27.3-26C5035r":
            raise SystemExit("未加载 asphalt 的 macOS 配置")
        if initial.board["payload"]["runtime"]["enabled"] is not False:
            raise SystemExit("启动配置中的 runtime 禁用设置没有生效")
        boot = initial.board["bootimg"]
        if boot.get("max_image_bytes") != 96 * 1024 * 1024:
            raise SystemExit("完整启动容器上限应为 96 MiB")
        if not boot["embed_payload"] or boot["image"].get("ramdisk_compression") != "uefi-chunks":
            raise SystemExit("内嵌 FAT 卷需由 UniXNURamDiskDxe 按块解压")
        default = "asphalt_macos_defconfig"
        if initial.config_name != default or initial.board["kernel"]["defconfig"] != default:
            raise SystemExit("默认配置不应选择 UFS 驱动")

        for name, ufs in (("asphalt_macos_ufs_defconfig", True), (default, False)):
            ctx = context("defconfig", name)
            cli.cmd_defconfig(ctx)
            flags = ctx.need_config()
            if flags["XNU_NATIVE_UFS"] or not flags["XNU_SOURCE_STORAGE"] or ufs_enabled(flags, None) != ufs:
                raise SystemExit(f"{name} 存储驱动选择错误")
            try:
                ufs_enabled(flags, "0" if ufs else "1")
            except SystemExit as error:
                if "ASPHALT_UFS" not in str(error):
                    raise
            else:
                raise SystemExit("环境变量覆盖了内核的 UFS 选择")
            for stage in ("kernel", "firmware", "package"):
                target = context("build", stage)
                if target.work != ctx.work or target.config_name != name:
                    raise SystemExit(f"{stage} 未沿用 {name}")
            print(f"PASS: {name} UFS={int(ufs)}, kernel/firmware/package configuration")
        if "userdata" in ctx.board or "userdata" in ctx.raw_board:
            raise SystemExit("检测到 userdata 目标或继承的镜像窗口")
        try:
            userdata.build(ctx, dry_run=True)
        except Error as error:
            if "no [userdata]" not in str(error):
                raise
        else:
            raise SystemExit("框架意外接受了 userdata 目标")

        dtb = dt.compile_hardware(ctx)
        # 另走固件构建实际使用的预检脚本，避免两条路径选中不同的 SoC 文件。
        preflight = Path(out) / "preflight.dtb"
        subprocess.run(
            [sys.executable, "-I", "-B", DEVICE / "scripts/build-hardware-dtb.py", "--output", preflight],
            env={**os.environ, "UNIXNU_DEVICE": str(DEVICE), "ASPHALT_SOC": str(args.soc.resolve())},
            check=True, stdout=subprocess.DEVNULL,
        )
        if preflight.read_bytes() != dtb.read_bytes():
            raise SystemExit("固件预检与框架的 DTB 不一致")
        root = dt.read_fdt(dtb.read_bytes())
        check_memory(dt, root, ctx.board)
        # 合成测试 ID 仅用于进程内转换。不读取设备 ID，不保存 ADT。
        adt = dt.generate(dtb, ctx.board, unique_chip_id="1")
        print(f"PASS: asphalt reference DTB {dtb.stat().st_size} B, ADT {len(adt)} B, no userdata")

    rejected = subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", storage],
        env={**os.environ, "ASPHALT_ROOT_PARTITION": "userdata"},
        capture_output=True, text=True, encoding="utf-8",
    )
    if rejected.returncode != 1 or "ASPHALT_ROOT_PARTITION" not in rejected.stderr:
        raise SystemExit("未拒绝使用 Android 数据分区作为根卷")
    print("PASS: userdata override refused")


if __name__ == "__main__":
    main()
