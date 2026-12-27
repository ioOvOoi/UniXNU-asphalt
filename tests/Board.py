#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""用本地 UniXNU 和 SM8475 仓库离线检查板级配置，不生成镜像或访问设备。"""
import argparse
import os
from pathlib import Path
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

    with tempfile.TemporaryDirectory() as out:
        # status 禁止自动获取缺失依赖。测试输出只写临时目录。
        options = cli.parser().parse_args([
            "status", "-D", str(DEVICE), "--out", out,
            "--local-module", f"soc:sm8475={args.soc.resolve()}",
        ])
        ctx = config.Context(options)
        if ctx.name != "asphalt" or ctx.board["board"]["os_profile"] != "macos-27.3-26C5035r":
            raise SystemExit("未加载 asphalt 的 macOS 配置")
        if ctx.config_name != "asphalt_macos_defconfig" or ctx.board["kernel"]["defconfig"] != ctx.config_name:
            raise SystemExit("默认配置不应选择 UFS 驱动")
        options.name = ctx.config_name
        cli.cmd_defconfig(ctx)
        flags = ctx.need_config()
        if flags["XNU_NATIVE_UFS"] or "-DXNU_ASPHALT_UFS=1" in flags["XNU_EXTRA_CFLAGS"]:
            raise SystemExit("默认内核启用了 UFS 驱动")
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
        root = dt.read_fdt(dtb.read_bytes())
        check_memory(dt, root, ctx.board)
        # 合成测试 ID 仅用于进程内转换。不读取设备 ID，不保存 ADT。
        adt = dt.generate(dtb, ctx.board, unique_chip_id="1")
        print(f"PASS: asphalt reference DTB {dtb.stat().st_size} B, ADT {len(adt)} B, no userdata")

    rejected = subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", DEVICE / "scripts/build-asphalt-source-storage.py"],
        env={**os.environ, "ASPHALT_ROOT_PARTITION": "userdata"},
        capture_output=True, text=True, encoding="utf-8",
    )
    if rejected.returncode != 1 or "ASPHALT_ROOT_PARTITION" not in rejected.stderr:
        raise SystemExit("未拒绝使用 Android 数据分区作为根卷")
    print("PASS: userdata override refused")


if __name__ == "__main__":
    main()
