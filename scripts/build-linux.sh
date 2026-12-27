#!/bin/bash
# 联想 Y700 二代 (TB320FC / SM8475) 的 Linux 构建入口。仅处理内核和固件组件。
# SRC 下需要 UniXNU，ASPHALT_SOC 指向本地 SM8475 仓库，UEFI 需要联想平台覆盖层。
# 默认选择 asphalt_macos_defconfig，显式指定 DEFCONFIG 才能编入板级 UFS 驱动。
set -euo pipefail
DEVICE=$(cd "$(dirname "$0")/.." && pwd -P)
SRC=${SRC:-$HOME/y700-macos/src}
UEFI=${UEFI:-$HOME/y700-macos/reference/uefi-liuqin}
DEFCONFIG=${DEFCONFIG:-asphalt_macos_defconfig}
case $DEFCONFIG in
  asphalt_macos_defconfig) ufs=0 ;;
  asphalt_macos_ufs_defconfig) ufs=1 ;;
  *) printf '未知的 asphalt DEFCONFIG %s\n' "$DEFCONFIG" >&2; exit 1 ;;
esac
if [[ ${ASPHALT_UFS:-$ufs} != "$ufs" ]]; then
  printf 'ASPHALT_UFS 与 %s 不一致，请使用 DEFCONFIG 选择存储驱动\n' "$DEFCONFIG" >&2
  exit 1
fi
[ $# -gt 0 ] || set -- kernel

# 在清除构建缓存或修改框架工作树前，先确认联想平台文件齐全。
for step in "$@"; do
  case $step in
    kernel|package|firmware|all) ;;
    *) printf '未知的构建步骤 %s\n' "$step" >&2; exit 1 ;;
  esac
  if [[ $step == firmware || $step == all ]]; then
    for file in Resources/Configs/asphalt.toml Platforms/Lenovo/asphaltPkg/asphalt.dsc; do
      if [[ ! -f "$UEFI/$file" ]]; then
        printf '缺少联想 UEFI 覆盖层文件 %s\n' "$UEFI/$file" >&2
        exit 1
      fi
    done
  fi
done

# 固件预检和框架必须使用同一份 SoC 文件。把路径固定到切换目录之前。
export ASPHALT_SOC
ASPHALT_SOC=$(cd "${ASPHALT_SOC:-$DEVICE/../UniXNU-sm8475-common}" && pwd -P)
UEFI=$(realpath -m "$UEFI")
cd "$SRC/UniXNU"
OUT_ROOT=${UNIXNU_OUT:-$PWD/out}
OUT="$OUT_ROOT/asphalt/macos-27.3-26C5035r/${DEFCONFIG%_defconfig}"
COMMON=(-D "$DEVICE" --out "$OUT_ROOT" --local-module "soc:sm8475=$ASPHALT_SOC")
if [[ -n ${PROXY:-} ]]; then
  export http_proxy="$PROXY" https_proxy="$PROXY"
fi
SYSTEM_PATH=$PATH
# The kernel step: the framework's Darwin cross toolchain, whose clang wrappers first in PATH prepend the
# target triple. The firmware and package steps build host tools (edk2 BaseTools) and the AARCH64 UEFI with
# the system toolchain, so they keep PATH clear of those wrappers (otherwise "cc"/"ld" resolve to the Mach-O
# tools) and name the GNU host tools explicitly; edk2's header.makefile only sets LD/AR/AS itself when CC is
# make's default, so an exported CC must come with them.
KERNEL_PATH=/opt/unixnu-linux/CommandLineTools/usr/bin:/opt/unixnu-linux/bin:$SYSTEM_PATH
# ... but the kernel step must not inherit a CC: XNU's makefiles take $(CC) from the environment, and the
# Darwin cross compiler is reached through the xcrun/clang wrappers the framework puts first in PATH.
GNU_HOST_TOOLS=(CC=/usr/bin/gcc CXX=/usr/bin/g++ LD=/usr/bin/ld AR=/usr/bin/ar AS=/usr/bin/as)

# 带 --os 的后续命令会让框架重新选取默认配置，覆盖已选的 UFS 配置。
# 框架按输出根目录共享 state.json。并发调用不能在编译中途切换配置。
mkdir -p "$OUT_ROOT"
exec 9>>"$OUT_ROOT/.asphalt-build.lock"
if ! flock -n 9; then
  printf '无法锁定 asphalt 输出目录 %s\n' "$OUT_ROOT" >&2
  exit 1
fi
export ASPHALT_UFS="$ufs"
python3 ./unixnu defconfig "$DEFCONFIG" "${COMMON[@]}"

stage() (
  case $1 in
    kernel)
      # 头文件补丁不在框架原有的缓存依赖中，只清理本次配置的安装标记。
      rm -f "$OUT"/tree/.cache/fakeroot/.xnu-*-headers
      python3 "$DEVICE/scripts/patch-unixnu-linux-env.py" --unixnu "$PWD"
      export PATH=$KERNEL_PATH
      python3 ./unixnu build kernel "${COMMON[@]}" -j "${JOBS:-$(nproc)}" ;;
    firmware)
      export PATH=$SYSTEM_PATH "${GNU_HOST_TOOLS[@]}"
      python3 ./unixnu build firmware "${COMMON[@]}" --uefi "$UEFI" ;;
    package)
      export PATH=$SYSTEM_PATH "${GNU_HOST_TOOLS[@]}"
      python3 ./unixnu build package "${COMMON[@]}" ;;
  esac
)
for s in "$@"; do
  if [ "$s" = all ]; then stage kernel; stage firmware; stage package; else stage "$s"; fi
done
