#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""在电脑上复核 TB320FC CN350 设备树和实验固件卷。所有输入均为本地文件。"""
import argparse
import hashlib
import json
from pathlib import Path
import runpy
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from PrepareFirmware import PARSER, STOCK, VENDOR_BOOT, require

DTBO = "f3eaf686dad18ef87227d22601a06a2f4d3fc560819485e6589e43f8301b9a34"


def verified(path, digest):
    with path.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == digest, f"输入与 CN350 不符 {path}")


def tree(folder, tmp):
    # 这两个索引来自国行 CN350 的 ro.boot.dtb_idx 和 ro.boot.dtbo_idx。
    vendor = folder / "vendor_boot.img"
    dtbo = folder / "dtbo.img"
    verified(vendor, VENDOR_BOOT)
    verified(dtbo, DTBO)
    with vendor.open("rb") as stream:
        header = stream.read(4096)
        prefix = struct.unpack_from("<I", header, 24)[0]
        pos = 4096 + (prefix + 4095) // 4096 * 4096
        for index in range(3):
            stream.seek(pos)
            magic, size = struct.unpack(">II", stream.read(8))
            require(magic == 0xD00DFEED, "DTB 序列不符")
            if index == 2:
                stream.seek(pos)
                (tmp / "Base.dtb").write_bytes(stream.read(size))
            pos += size
    with dtbo.open("rb") as stream:
        _, _, _, step, count, offset = struct.unpack(">6I", stream.read(24))
        require(count > 14, "DTBO 缺少国行覆盖层")
        stream.seek(offset + 14 * step)
        size, pos = struct.unpack(">II", stream.read(8))
        stream.seek(pos)
        (tmp / "Panel.dtbo").write_bytes(stream.read(size))
    path = tmp / "Merged.dtb"
    subprocess.run(["fdtoverlay", "-i", tmp / "Base.dtb", "-o", path, tmp / "Panel.dtbo"], check=True)
    return path


def check_board(path):
    def read(node, key, kind="u"):
        result = subprocess.check_output(["fdtget", "-t", kind, path, node, key], text=True).strip()
        return result if kind == "s" else [int(value) for value in result.split()]

    require(read("/", "region_country", "s") == "PRC" and read("/", "qcom,msm-id") == [531, 65536],
            "国行板型不符")
    require(read("/memory", "reg") == [0, 0, 0, 0], "请检查运行时 DRAM 来源")
    require(read("/reserved-memory/splash_region", "reg") == [0, 0xB8000000, 0, 0x2B00000],
            "启动画面预留区不符")
    ramoops = "/reserved-memory/ramoops_region"
    props = subprocess.check_output(["fdtget", "-p", path, ramoops], text=True).split()
    require("reg" not in props and read(ramoops, "size") == [0, 0x200000], "ramoops 并非预期的动态申请")
    gpio = read("/soc/pinctrl@f000000", "phandle")[0]
    touch = "/soc/spi@990000/novatek@0"
    require(read(touch, "compatible", "s") == "novatek,NVT-ts-spi" and
            read(touch, "spi-max-frequency") == [9600000] and
            read(touch, "novatek,irq-gpio")[:2] == [gpio, 21] and
            read(touch, "novatek,reset-gpio")[:2] == [gpio, 20], "触控接线不符")
    light = "/soc/i2c@988000/ktz8866_bkl@11"
    for pin, number in (("hwen", 62), ("enp", 61), ("enn", 65)):
        require(read(light, f"bkl,{pin}-gpio")[:2] == [gpio, number], "背光接线不符")
    require(read("/soc/ufshc@1d84000", "lanes-per-direction") == [2] and
            read("/soc/ufsphy_mem@1d80000", "compatible", "s") == "qcom,ufs-phy-qmp-v4-cape",
            "UFS 拓扑不符")
    require(read("/chosen", "stdout-path", "s") == "/soc/qcom,qup_uart@99c000:115200n8", "串口路径不符")
    print("PASS 国行 DTB 2、DTBO 14、预留区、触控、背光、UFS 与串口声明。动态分配仍待实测。")


def check_fd(args):
    stock = args.stock_dir / "uefi.img"
    verified(stock, STOCK)
    parser = args.uefi / "scripts/import-liuqin-binaries.py"
    require(hashlib.sha256(parser.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == PARSER,
            "解析器版本不符")
    volumes = runpy.run_path(str(parser))["volumes"]
    original, result = {}, {}
    require(args.fd.stat().st_size == 0x300000, "固件大小不符")
    volumes(stock.read_bytes(), original)
    volumes(args.fd.read_bytes(), result)
    report = json.loads(args.manifest.read_bytes())
    require(report["uefi_elf_sha256"] == STOCK and not report["missing"], "清单不匹配")
    for key, field, count in (("modules", "pe32", 38), ("raw", "raw", 3)):
        require(len({r["guid"] for r in report[key]}) == count, f"{key} 数量不符")
        for item in report[key]:
            guid = item["guid"]
            data = getattr(result[guid], field)
            require(data and data == getattr(original[guid], field) and
                    hashlib.sha256(data).hexdigest() == item["sha256"], f"厂商文件不符 {guid}")
    apps = {m.ui: m.pe32 for m in result.values() if m.pe32}
    expected = {"DarwinBoot", "UniXNU", "UniXNUDxe", "UniXNURamDiskDxe", "SimpleFbDxe"}
    excluded = {"MassStorage", "UFSDxe", "SdccDxe", "UsbMassStorageDxe", "UsbMsdDxe", "SPMI",
                "PmicGlinkDxe", "PmicDxe", "ButtonsDxe", "PongBootMemoryDxe"}
    require(expected <= apps.keys() and not excluded.intersection(apps), "固件组件选择不符")
    driver = apps["UniXNURamDiskDxe"]
    require(b"UNXNFAT1" in driver and b"no packed volume at configured boundary" in driver,
            "请核对 DEBUG 驱动的分块解压及前缀支持")
    print("PASS 3 MiB 实验卷，38 个联想程序、3 份配置与原厂逐字节一致，核心组件和排除项符合预期。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock-dir", type=Path, required=True)
    parser.add_argument("--uefi", type=Path)
    parser.add_argument("--fd", type=Path)
    parser.add_argument("--manifest", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        check_board(tree(args.stock_dir, Path(tmp)))
    if args.fd or args.manifest or args.uefi:
        require(args.fd and args.manifest and args.uefi, "复核固件须同时给出 --fd、--manifest、--uefi")
        check_fd(args)
