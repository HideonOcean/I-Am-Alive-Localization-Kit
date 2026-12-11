# -*- coding: utf-8 -*-
"""
给描述符里 w/h=0 的字形（空格、nbsp 等）分配一个透明的占位框。

问题
----
`snowb-bmf` 对无墨迹的字符输出 `.fnt` 记录 `width=0 height=0 xoffset=0 yoffset=0`，
FFDConverter 原样搬进描述符 → 记录变成 `w=0, h=0, UV=(0,0)-(0,0)`。

实测对照（`Ford's_Folly_Latin.ffd`）：

| | 空格 U+0020 | nbsp U+00A0 |
| --- | --- | --- |
| 3DM（游戏内可用） | w=5, h=5, UV 有效 | w=5, h=5, UV 有效 |
| 我们（崩溃） | **w=0, h=0, UV 全 0** | **w=0, h=0, UV 全 0** |

空格是 UI 里最高频的字符。让引擎按 0×0 框、或按 UV(0,0) 去采样，都存在越界风险。

处理
----
给这些字形挖一个已有的透明区域作为占位（默认取图集右下角 8×8 方块），
把 `w/h` 设为与 3DM 同量级（默认 5×5），UV 指向那个透明方块。
**不改图集像素**（那里本来就是空的）。xadvance 保持不变。

用法
----
    python script/fix_ffd_blanks.py <x.ffd> <out.ffd> [--atlas-w W --atlas-h H]
                                    [--box 5] [--spot-x X --spot-y Y]
"""
import argparse
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def tables(b):
    import analyze_font as af
    d = af.parse_descriptor(b)
    cnt, hl = d['count'], d['header_len']
    p = hl + 2 + (cnt + 1) * 2
    p += cnt * 2 + 6
    p += cnt * 2          # table4
    p += cnt * 2          # table5
    kern = struct.unpack_from('<H', b, p)[0]
    p += 2 + kern * 6
    return d, cnt, p, d['rec_start']


def fix(path, out, atlas_w, atlas_h, box, spot, verbose=True):
    b = bytearray(Path(path).read_bytes())
    d, cnt, names_start, rec_start = tables(b)

    sx, sy = spot
    u0 = sx / atlas_w
    v0 = sy / atlas_h
    u1 = (sx + box) / atlas_w
    v1 = (sy + box) / atlas_h

    fixed = []
    for i in range(cnt):
        o = rec_start + i * 27
        cp = struct.unpack_from('<H', b, o)[0]
        w, h = struct.unpack_from('<HH', b, o + 23)
        if w == 0 or h == 0:
            struct.pack_into('<ffff', b, o + 3, u0, v0, u1, v1)
            struct.pack_into('<HH', b, o + 23, box, box)
            fixed.append(cp)
            if verbose:
                print('  U+%04X %r -> w/h=%d/%d UV=(%.5f,%.5f)-(%.5f,%.5f)'
                      % (cp, chr(cp), box, box, u0, v0, u1, v1))

    Path(out).write_bytes(bytes(b))
    return fixed


def main():
    ap = argparse.ArgumentParser(description='给 w/h=0 的字形分配透明占位框')
    ap.add_argument('ffd')
    ap.add_argument('out')
    ap.add_argument('--atlas-w', type=int, required=True)
    ap.add_argument('--atlas-h', type=int, required=True)
    ap.add_argument('--box', type=int, default=5, help='占位框边长（3DM 用 5）')
    ap.add_argument('--spot-x', type=int, default=0)
    ap.add_argument('--spot-y', type=int, default=0)
    args = ap.parse_args()

    fixed = fix(args.ffd, args.out, args.atlas_w, args.atlas_h,
                args.box, (args.spot_x, args.spot_y))
    print('%s: 修复 %d 个空白字形 → %s' % (Path(args.ffd).name, len(fixed), args.out))


if __name__ == '__main__':
    main()
