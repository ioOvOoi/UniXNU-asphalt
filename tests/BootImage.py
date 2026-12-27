#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""用合成数据检查国行启动容器的大小和压缩回读。所有临时产物随测试删除。"""
import argparse
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import tomllib
from types import SimpleNamespace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unixnu", type=Path, required=True)
    parser.add_argument("--uefi", type=Path, required=True, help="锁定的 Mu-Silicium 源码根目录")
    parser.add_argument("--check-zero-offset", action="store_true", help="还要验证框架的 ARM64 偏移选项")
    args = parser.parse_args()
    sys.path.insert(0, str(args.unixnu.resolve() / "scripts"))
    from unixnu import bootimg, ramdisk
    from unixnu.util import Error, sha256_file

    board = tomllib.loads((Path(__file__).resolve().parents[1] / "board.toml").read_text("utf8"))
    with tempfile.TemporaryDirectory(prefix="asphalt-pack-") as folder:
        work = Path(folder)
        # 单独搭建打包器测试环境，不引用任何真机固件、个人标识或真实分区。
        for name in ("BootShim/BootShim.S", "Resources/Scripts/mkbootimg.py"):
            target = work / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(args.uefi / name, target)
        config = work / "Resources/Configs/asphalt.toml"
        config.parent.mkdir()
        config.write_text("[uefi_fd]\nbase = 0xA7100000\nsize = 0x300000\n", encoding="utf8")
        dummy = work / "dummy.fd"
        dummy.write_bytes(bytes(0x300000))
        dtb = work / "dummy.dtb"
        subprocess.run(["dtc", "-I", "dts", "-O", "dtb", "-o", dtb],
                       input=b'/dts-v1/; / { compatible = "asphalt,host-only"; };', check=True)
        source = work / "input"
        with source.open("wb") as stream:
            stream.truncate(board["payload"]["size_mib"] * 1024 * 1024)
            stream.seek(1024 * 1024 - 4)
            stream.write(b"test-data")
        ctx = SimpleNamespace(board=board, work=work, tree=work)
        image = bootimg.build(ctx, work, dummy, dtb, source)
        report = json.loads((image.parent / "boot.json").read_text("utf8"))
        if report["ramdisk_encoding"] != "uefi-chunks" or image.stat().st_size > 96 * 1024 * 1024:
            raise SystemExit("未按预期压缩，或完整启动容器超出 CN350 限制")
        data = image.read_bytes()
        kernel_size, packed_size = struct.unpack_from("<II", data, 8)
        if data[:8] != b"ANDROID!" or struct.unpack_from("<I", data, 40)[0] != 4:
            raise SystemExit("需要 Android v4 启动头")
        os_version = struct.unpack_from("<I", data, 16)[0]
        if os_version != (13 << 25) | (25 << 4) | 2:
            raise SystemExit("版本或补丁字段与原厂 CN350 的启动头不符")
        # 明确观察原始框架的行为，不能据此推断联想 ABL 会将绝对地址当作合法偏移。
        offset, span = struct.unpack_from("<QQ", data, 4096 + 8)
        if data[4096 + 56:4096 + 60] != b"ARM\x64" or (offset, span) != (
                0xA7100000, report["shim_bytes"] + 0x300000):
            raise SystemExit("BootShim 头与非零固件地址或逻辑长度不符")
        start = 4096 + (kernel_size + 4095) // 4096 * 4096
        packed = work / "packed"
        packed.write_bytes(data[start:start + packed_size])
        restored = work / "restored"
        ramdisk.decode(packed, restored)
        if sha256_file(source) != sha256_file(restored):
            raise SystemExit("解压后的逻辑数据不一致")

        if args.check_zero_offset:
            # 不带载荷重打包，单独比较 shim。FD 拷贝循环的机器码应逐字节保持一致。
            with config.open("a", encoding="utf8") as stream:
                stream.write("\n[boot_shim]\nrequires_kernel_header = true\ntext_offset = 0\n")
            probe = bootimg.build(ctx, work, dummy, dtb, output=work / "probe" / "probe.img")
            original = data[4096:4096 + report["shim_bytes"]]
            actual = probe.read_bytes()[4096:4096 + len(original)]
            if actual != original[:8] + bytes(8) + original[16:]:
                raise SystemExit("框架未单独清零 ARM64 text_offset")
            print("PASS 原始 FD 地址 0xA7100000，ARM64 text_offset 置零，拷贝指令和长度不变")

        # 直接让框架走一次超限路径，确认它保留上一次成功的构建。
        board["bootimg"]["image"]["ramdisk_compression"] = "none"
        try:
            bootimg.build(ctx, work, dummy, dtb, source)
        except Error as exc:
            if "exceeding the qualified limit 100663296" not in str(exc):
                raise
        else:
            raise SystemExit("打包器没有拒绝超限镜像")
        if sha256_file(image) != report["image_sha256"]:
            raise SystemExit("超限构建覆盖了上次的结果")
        print(f"PASS 逻辑数据 {source.stat().st_size} 字节，合成容器 {len(data)} 字节，双向校验通过，拒绝超限并保留先前结果")


if __name__ == "__main__":
    main()
