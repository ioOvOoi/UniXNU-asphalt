// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <stddef.h>
#include <stdint.h>

namespace AsphaltTouch {

constexpr unsigned Width = 1600;
constexpr unsigned Height = 2560;
constexpr unsigned MaxContacts = 10;

struct Contact {
    uint16_t x, y;
    uint8_t id;
};

struct Report {
    Contact points[MaxContacts];
    unsigned count;
};

// 只接收正常触控模式的手指报告，不用于休眠唤醒手势。
// 解码失败时保留上一帧，成功且 count == 0 表示全部抬起。
bool decode(const uint8_t *frame, size_t size, Report &report);

// 对应 liuqin 的横屏拷贝方向。只有显示端采用这个方向时才调用。
inline Contact landscape(Contact p)
{
    return {p.y, static_cast<uint16_t>(Width - 1 - p.x), p.id};
}

} // namespace AsphaltTouch
