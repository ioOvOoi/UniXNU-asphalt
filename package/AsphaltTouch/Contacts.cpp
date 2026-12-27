// SPDX-License-Identifier: GPL-2.0-or-later
// 报文依据 lenovo-basements/lenovo-sm8475-mainline 的 novatek-nt36523n.c。
// 不初始化控制器，不加载固件，不访问 SPI 或用户输入设备。
#include "Contacts.h"

namespace AsphaltTouch {

static uint16_t coordinate(const uint8_t *p)
{
    return static_cast<uint16_t>((p[0] << 8) | p[1]);
}

bool decode(const uint8_t *frame, size_t size, Report &report)
{
    // 联想主线驱动读取 108 字节。前 65 字节是可单独校验的触点区。
    constexpr size_t CheckedBytes = 65;
    if (!frame || (size != CheckedBytes && size != 108))
        return false;

    bool reset = true, handshake = true;
    for (unsigned i = 0; i < 6; ++i) {
        reset &= frame[i] == 0xfd || frame[i] == 0xfe;
        handshake &= frame[i] == 0x77;
    }
    if (reset || handshake || ((frame[0] >> 3) == 30 && frame[1] == 5))
        return false;

    uint8_t sum = 0;
    for (size_t i = 0; i < CheckedBytes; ++i)
        sum += frame[i];
    if (sum)
        return false;

    Report next = {};
    unsigned seen = 0;
    for (unsigned i = 0; i < MaxContacts; ++i) {
        const uint8_t *point = frame + 6 * i;
        const unsigned state = point[0] & 7;
        if (state != 1 && state != 2)
            continue;

        const uint8_t id = point[0] >> 3;
        if (id == 0 || id > MaxContacts || (seen & (1u << id)))
            return false;
        seen |= 1u << id;

        // 原始坐标精度为 1/10 像素。包含右下边界，映射到最后一个有效像素。
        const unsigned x = coordinate(point + 1), y = coordinate(point + 3);
        if (x > Width * 10 || y > Height * 10)
            return false;
        next.points[next.count++] = {
            static_cast<uint16_t>(x == Width * 10 ? Width - 1 : x / 10),
            static_cast<uint16_t>(y == Height * 10 ? Height - 1 : y / 10),
            id
        };
    }
    report = next;
    return true;
}

} // namespace AsphaltTouch
