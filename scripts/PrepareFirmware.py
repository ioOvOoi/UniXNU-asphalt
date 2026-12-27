#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""从锁定的 SM8475 源码及本地联想 CN350 UEFI 生成离线实验平台。输出仅含构建输入。"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import runpy
import shutil
import struct
import subprocess
import sys
import tempfile

# 模板源自 d97-uefi-liuqin 54cbe7de。只使用 Device-Binaries 的 INF 文本描述。
STOCK = "32d98d3ebf22eb08552e1e184a92fc497f12d357a22215ebd6e71fa55ec2410c"
VENDOR_BOOT = "071718c256597cad0a870151079b9bde67db919143cf940d208ba7e224a83156"
PARSER = "a08419461e7244b8cff3e9c471074d0e9c0811ae9506758eac81db3c8fae82cf"
PLATFORM_GUID = "8940D62E-A861-4604-A87E-4AF93D8FBEA2"
RAMDISK = "UniXNUPkg/Driver/UniXNURamDiskDxe/UniXNURamDiskDxe.inf"
# 框架仍需 DiskIo、Partition 和 Fat 来访问内存盘。此阶段不枚举实体磁盘。
OMIT = {
    "SPMIDxe", "PmicDxeLa", "PmicGlinkDxe", "ButtonsDxe",
    "UFSDxe", "SdccDxe", "UsbMassStorageDxe", "UsbMsdDxe", "UCDxe",
}


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf8", newline="\n")


def memory_map(source, cfg):
    # FD 原厂窗口只切分一次。另保留国行 DTB 2 + DTBO 14 中的 QTEE 区。
    regions = []
    for row in cfg.splitlines():
        if not row.startswith("0x"):
            continue
        start, size, label, hob, resource, capability, kind, attr = map(str.strip, row.split(","))
        start, size = int(start, 0), int(size, 0)
        if hob == "AddDynamicMem":
            # 本版 Silicium 没有动态枚举。只对原厂标记的预留区采用静态保留。
            require(kind == "Reserv", "未知动态内存类型")
            hob = "AddMem"
        if label == '"UEFI FD"':
            require((start, size) == (0xA7000000, 0x400000), "FD 窗口与 CN350 不符")
            regions.append((start, 0x100000, '"FD Reserved"', hob, resource, capability, kind, attr))
            start, size = 0xA7100000, 0x300000
        regions.append((start, size, label, hob, resource, capability, kind, attr))
    regions.append((0xE9B00000, 0x500000, '"QTEE"', "AddMem", "MEM_RES", "UNCACHEABLE",
                    "Reserv", "UNCACHED_UNBUFFERED_XN"))
    ordered = sorted(regions)
    for current, following in zip(ordered, ordered[1:]):
        require(current[0] + current[1] <= following[0], f"重叠区 {current[2]} / {following[2]}")
    index = {label: (start, size) for start, size, label, *_ in regions}
    require(index['"Kernel"'] == (0xA8000000, 0x10000000) and
            index['"Display Reserved"'] == (0xB8000000, 0x2B00000), "内核或显示保留区不匹配")
    entries = [
        f"  {{{label}, {start:#x}, {size:#x}, {', '.join(attrs)}}},"
        for start, size, label, *attrs in regions
    ]
    prefix, body = source.split("gMemoryDescriptor[] = {")
    return prefix + "gMemoryDescriptor[] = {\n" + "\n".join(entries) + "\n};" + body.split("};", 1)[1]


def dsc(source, prefix):
    head, tail = source.split("  # Vendor UEFI modules")
    text = head + "  BINARIES_DEVICE                = asphalt\n\n" + tail[tail.index("  # 0 = SM8475"):]
    text = text.replace("[PcdsFixedAtBuild]", "[PcdsFixedAtBuild]\n"
                        f"  gUniXNUPkgTokenSpaceGuid.PcdUniXNUPackedInitrdPrefixSize|{prefix}")
    return (text.replace("58CB8227-94CC-46C3-991A-574007556732", PLATFORM_GUID)
            .replace("Pad_6_Pro_liuqin", "TB320FC_PRC")
            .replace('"Xiaomi"', '"Lenovo"').replace('"Pad 6 Pro"', '"Legion Y700 Gen 2"')
            .replace("PcdFrameBufferWidth|1800", "PcdFrameBufferWidth|1600")
            .replace("PcdFrameBufferHeight|2880", "PcdFrameBufferHeight|2560")
            .replace("liuqinPkg/", "asphaltPkg/").replace("liuqin.fdf", "asphalt.fdf")
            .replace("= liuqin\n", "= asphalt\n").replace("Build/liuqinPkg", "Build/asphaltPkg")
            .replace('"liuqin"', '"asphalt"')
            .replace("pongPkg/Drivers/PongBootMemoryDxe/PongBootMemoryDxe.inf", RAMDISK))


def includes(text):
    # 只保留 SimpleFb 分支。启动图由 ABL 初始化，不套用其他平板的面板数据。
    text = re.sub(r"(?ms)^!if \$\(USE_CUSTOM_DISPLAY_DRIVER\) == 1\n(.*?)^!endif\n",
                  lambda m: m[1].partition("!else\n")[2], text)
    text = re.sub(r"(?ms)^  # The stock liuqin.*?^!endif\n", "", text)
    return "".join(line for line in text.splitlines(True)
                   if not (line.strip().startswith("INF ") and Path(line.strip()).stem in OMIT))


def platform(src, dest, cfg, prefix):
    write(dest / "asphalt.dsc", dsc((src / "liuqin.dsc").read_text("utf8"), prefix))
    fdf = (src / "liuqin.fdf").read_text("utf8")
    fdf = re.sub(r"(?ms)^!if \$\(LIUQIN_INITRD_DISK_ENABLED\) == 1\n.*?^!endif",
                 "  INF " + RAMDISK, fdf)
    require(fdf.count(RAMDISK) == 1, "未找到锁定的内存盘驱动入口")
    # 略过高通额外的 MassStorage 程序，仅使用 Silicium 的公共项。
    write(dest / "asphalt.fdf", fdf.replace("!include QcomPkg/Extra.fdf.inc",
                                            "!include SiliciumPkg/Extra.fdf.inc"))
    infs = set()
    for name in ("APRIORI.inc", "DXE.inc", "RAW.inc"):
        text = includes((src / "Include" / name).read_text("utf8"))
        write(dest / "Include" / name, text)
        infs.update(re.findall(r"(?m)^\s*INF\s+Binaries/\$\(BINARIES_DEVICE\)/(\S+\.inf)", text))
    for lib in ("MemoryMapLib", "ConfigurationMapLib"):
        path = Path("Library") / lib / lib
        (dest / path.parent).mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src / path.with_suffix(".inf"), dest / path.with_suffix(".inf"))
        source = (src / path.with_suffix(".c")).read_text("utf8")
        source = "/** @file\n  Lenovo TB320FC CN350 / SM8475\n\n  SPDX" + source.split("  SPDX", 1)[1]
        if lib == "MemoryMapLib":
            source = memory_map(source, cfg)
        else:
            # 原厂值。沿用 SimpleFb 同步显示，未启用厂商面板初始化线程。
            source = source.replace('"PilSubsysDbgCookieVal", 0x53444247', '"PilSubsysDbgCookieVal", 0x10')
        write(dest / path.with_suffix(".c"), source)
    return sorted(infs)


def generate(args, target):
    stock = args.stock.read_bytes()
    require(hashlib.sha256(stock).hexdigest() == STOCK, "只接受验证过的 TB320FC 国行 CN350 未裁剪 uefi.img")
    with (args.vendor_boot or args.stock.with_name("vendor_boot.img")).open("rb") as f:
        require(hashlib.file_digest(f, "sha256").hexdigest() == VENDOR_BOOT, "需要配套 CN350 vendor_boot.img")
        f.seek(0)
        header = f.read(2128)
    prefix = struct.unpack_from("<I", header, 24)[0]
    require(header[:8] == b"VNDRBOOT" and struct.unpack_from("<II", header, 8) == (4, 4096) and
            struct.unpack_from("<I", header, 2116)[0] == 1, "需要单段 vendor ramdisk 的 v4 镜像")
    importer = args.uefi / "scripts/import-liuqin-binaries.py"
    require(hashlib.sha256(importer.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == PARSER,
            "请使用锁定版本的 Mu-Silicium 工具")
    reader = runpy.run_path(str(importer))
    modules = {}
    reader["volumes"](stock, modules)
    by_name = {item.ui: item for item in modules.values() if item.ui}
    cfg = by_name["uefiplat.cfg"].raw.decode("ascii")
    panel = by_name["Panel_nt36523n_144hz_fhd_plus_dsc_vid_cphy.xml"].raw
    require(b"<HorizontalActive>1600<" in panel and b"<VerticalActive>2560<" in panel,
            "CN350 面板分辨率不符")
    pkg = target / "Platforms/Lenovo/asphaltPkg"
    drivers = platform(args.uefi / "Platforms/Xiaomi/liuqinPkg", pkg, cfg, prefix)
    out = target / "Binaries/asphalt"
    with tempfile.TemporaryDirectory() as temp:
        # 仅读取 INF 描述。代码段、DEPEX 和 RAW 均从已核对摘要的本机型固件取出。
        templates = Path(temp)
        for rel in drivers:
            path = args.templates / rel
            info = reader["parse_inf"](path)
            require(info["guid"] in modules and modules[info["guid"]].pe32, f"联想固件缺少 {rel}")
            require(all(Path(name).name == name for _, name in info["bins"]), f"描述路径异常 {rel}")
            copy_to = templates / rel
            copy_to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, copy_to)
        subprocess.run([sys.executable, "-I", "-B", importer, "--uefi-elf", args.stock,
                        "--template", templates, "--out", out, "--raw-inc", pkg / "Include/RAW.inc"],
                       check=True)
    report = json.loads((out / "manifest.json").read_bytes())
    require(report["uefi_elf_sha256"] == STOCK and not report["missing"], "本机型固件组件不完整")
    require(len(report["modules"]) == len(drivers) and all(x["matched_by"] == "guid" for x in report["modules"]),
            "要求所有联想模块都有明确的 GUID 匹配")
    write(target / "Resources/Configs/asphalt.toml",
          "[boot_shim]\nrequires_kernel_header = true\ntext_offset = 0\n\n"
          "[uefi_fd]\nbase = 0xA7100000\nsize = 0x300000\n\n[boot_image]\nheader_version = 4\n")
    print(f"CN350 已核对 {len(drivers)} 个联想模块和 {len(report['raw'])} 份配置。仅供电脑端构建。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--uefi", type=Path, required=True, help="锁定版 Mu-Silicium 源码")
    parser.add_argument("--stock", type=Path, required=True, help="本地 CN350 uefi.img")
    parser.add_argument("--vendor-boot", type=Path, help="默认取同目录的 vendor_boot.img")
    parser.add_argument("--templates", type=Path, help="锁定的 Device-Binaries/pong 目录，仅使用 INF")
    parser.add_argument("--output", type=Path, required=True, help="独立的新目录，包含原厂组件，禁止公开")
    args = parser.parse_args()
    args.templates = args.templates or args.uefi / "Binaries/pong"
    require(not args.output.exists(), "请指定尚不存在的输出目录")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        stage = Path(tmp) / "overlay"
        generate(args, stage)
        stage.rename(args.output)


if __name__ == "__main__":
    main()
