// SPDX-License-Identifier: GPL-2.0-or-later
// 直接调用生产 GPT 解析器。只提供内存中的合成扇区，没有磁盘或 USB 接口。
#ifdef NDEBUG
#error "此测试需要启用断言"
#endif
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <strings.h>

#define OPENSSL_API_COMPAT 0x10101000L
#include <openssl/sha.h>
#define NATIVE_UFS_SM8475 1
#include "../package/AsphaltUfs/EldenBuildConfig.h"
#include "../package/AsphaltUfs/GccUfs.h"
#include "../package/AsphaltUfs/RootDiagnostics.h"

static UfsRootDiagnostics gRootDiagnostic;
static constexpr unsigned gRootLun = 0;
static constexpr int kIOReturnSuccess = 0;
static constexpr size_t kDataMax = 4 * 4096;
static uint8_t scratch[kDataMax], header[4096], entries[kDataMax];
static unsigned reads;

static void *IOMallocData(size_t bytes)
{
    assert(bytes == sizeof(scratch));
    return scratch;
}

static int hostRead4k(unsigned lun, uint64_t lba, unsigned count, uint8_t *out)
{
    assert(lun == 0);
    ++reads;
    if (lba == 1 && count == 1)
        memcpy(out, header, sizeof(header));
    else if (lba == 2 && count == 4)
        memcpy(out, entries, sizeof(entries));
    else if (lba == 32 && count == 1)
        memset(out, 0, 4096); // 独立测试分区，没有根镜像。
    else
        assert(false && "访问了未允许的扇区");
    return kIOReturnSuccess;
}

#include "../package/AsphaltUfs/RootLayout.h"

static void put(uint8_t *p, uint32_t value)
{
    for (unsigned i = 0; i < 4; ++i)
        p[i] = static_cast<uint8_t>(value >> (i * 8));
}

static void entry(unsigned slot, const char *name, unsigned first, unsigned last)
{
    uint8_t *p = entries + (slot - 1) * 128;
    memset(p, 0, 128);
    p[0] = 1;
    p[16] = static_cast<uint8_t>(slot);
    put(p + 32, first);
    put(p + 40, last);
    for (unsigned i = 0; name[i]; ++i)
        p[56 + 2 * i] = name[i];
    put(header + 88, rootCrc32(entries, sizeof(entries)));
    put(header + 16, rootCrc32(header, 92, true));
}

int main()
{
    assert(!strcmp(UFS_ROOT_PARTITION, "unixnu"));
    assert(GCC_UFS_PAGE == 0x87000 && !UFS_HAS_MEM_PHY_GDSC);
    assert(!ufsBusClocksOn(0, 1, 1, 1));
    assert(!ufsBusClocksOn(0x80000000, 1, 0x80000001, 1));
    assert(ufsBusClocksOn(0x80000000, 1, 0x80000003, 1));

    memcpy(header, "EFI PART", 8);
    put(header + 8, 0x10000);
    put(header + 12, 92);
    put(header + 24, 1);
    put(header + 32, 8191);
    put(header + 40, 6);
    put(header + 48, 8186);
    put(header + 72, 2);
    put(header + 80, 128);
    put(header + 84, 128);
    entry(15, "userdata", 100, 8186);

    RootLayout layout;
    const char *why = nullptr;
    assert(!findRootLayout(&layout, &why, "userdata", 8191));
    assert(!strcmp(why, "Android userdata is reserved") && reads == 0);
    assert(!findRootLayout(&layout, &why, UFS_ROOT_PARTITION, 8191));
    assert(!strcmp(why, "no selected root partition") && reads == 2);

    entry(1, "unixnu-old", 32, 63);
    assert(!findRootLayout(&layout, &why, UFS_ROOT_PARTITION, 8191));
    assert(!strcmp(why, "no selected root partition") && reads == 4);
    entry(1, "unixnu", 32, 63);
    assert(findRootLayout(&layout, &why, UFS_ROOT_PARTITION, 8191));
    assert(layout.userdataFirst == 32 && layout.userdataLast == 63);
    assert(layout.manifestStatus == 1 && reads == 7);

    entry(2, "unixnu", 64, 95);
    assert(!findRootLayout(&layout, &why, UFS_ROOT_PARTITION, 8191));
    assert(!strcmp(why, "duplicate root partition") && reads == 9);
    entry(2, "other", 64, 100);
    assert(!findRootLayout(&layout, &why, UFS_ROOT_PARTITION, 8191));
    assert(!strcmp(why, "GPT partition overlap") && reads == 11);
    puts("PASS: synthetic GPT selection, no Android data reads, SM8475 clock gates");
}
