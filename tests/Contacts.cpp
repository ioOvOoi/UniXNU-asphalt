// SPDX-License-Identifier: GPL-2.0-or-later
// 仅用合成报文验证坐标和错误处理，不访问设备。
#include "../package/AsphaltTouch/Contacts.h"
#ifdef NDEBUG
#error "触点测试需要启用断言"
#endif
#include <cassert>
#include <cstdio>
#include <initializer_list>

using namespace AsphaltTouch;

static void checksum(uint8_t *frame)
{
    frame[64] = 0;
    for (unsigned i = 0; i < 64; ++i)
        frame[64] -= frame[i];
}

static void point(uint8_t *p, unsigned id, unsigned x, unsigned y, unsigned state = 1)
{
    p[0] = (id << 3) | state;
    p[1] = x >> 8;
    p[2] = x;
    p[3] = y >> 8;
    p[4] = y;
}

int main()
{
    uint8_t frame[108] = {};
    Report out = {};
    point(frame, 1, 0, 0);
    point(frame + 6, 2, 16000, 25600, 2);
    point(frame + 12, 3, 8009, 12809);
    point(frame + 18, 4, 15999, 0);
    point(frame + 24, 5, 0, 25599);
    checksum(frame);
    assert(decode(frame, 65, out) && out.count == 5);
    assert(out.points[1].x == 1599 && out.points[1].y == 2559);
    assert(out.points[2].x == 800 && out.points[2].y == 1280);
    assert(landscape(out.points[0]).x == 0 && landscape(out.points[0]).y == 1599);
    assert(landscape(out.points[1]).x == 2559 && landscape(out.points[1]).y == 0);
    assert(landscape(out.points[3]).x == 0 && landscape(out.points[3]).y == 0);
    assert(landscape(out.points[4]).x == 2559 && landscape(out.points[4]).y == 1599);

    for (unsigned i = 0; i < 10; ++i)
        point(frame + 6 * i, i + 1, 50 * i, 100 * i);
    checksum(frame);
    frame[107] = 42;
    assert(decode(frame, sizeof(frame), out) && out.count == 10);
    assert(out.points[9].id == 10 && out.points[9].x == 45 && out.points[9].y == 90);

    assert(!decode(nullptr, 65, out));
    assert(!decode(frame, 64, out));
    assert(!decode(frame, 107, out));
    frame[64] ^= 1;
    assert(!decode(frame, 65, out));
    for (unsigned id : {0u, 1u, 11u}) {
        point(frame + 54, id, 0, 0);
        checksum(frame);
        assert(!decode(frame, 65, out));
    }
    point(frame + 54, 10, 16001, 0);
    checksum(frame);
    assert(!decode(frame, 65, out));
    point(frame + 54, 10, 0, 25601);
    checksum(frame);
    assert(!decode(frame, 65, out));
    assert(out.count == 10 && out.points[9].id == 10 && out.points[9].x == 45);

    uint8_t special[65] = {};
    for (unsigned marker : {0xfdu, 0xfeu, 0x77u}) {
        for (unsigned i = 0; i < 6; ++i)
            special[i] = marker;
        checksum(special);
        assert(!decode(special, 65, out));
    }
    special[0] = 30 << 3;
    special[1] = 5;
    checksum(special);
    assert(!decode(special, 65, out) && out.count == 10);
    uint8_t released[65] = {};
    point(released, 1, 1, 1, 3);
    checksum(released);
    assert(decode(released, sizeof(released), out) && out.count == 0);
    std::puts("PASS: NT36523N synthetic contacts");
}
