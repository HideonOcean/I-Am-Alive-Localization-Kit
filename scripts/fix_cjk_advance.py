# -*- coding: utf-8 -*-
"""
统一汉字的 xadvance —— 中文排版要求全角统一步进，且相对拉丁的疏密要合乎惯例。

## 一、advance 的真实单位

`table4` 每字形 = `[u8 unk][u8 xadvanceScale]`，
**本作引擎把 `xadvanceScale` 当像素步进直接用，不除以 2**。

判据「`xoff + 记录宽 <= advance`」在 12 个样本上全为 100%（`<= scale/2` 只有 0~58%）；
3DM 的汉字 `scale=100`、记录宽 70px，按 50 理解则 1,400 字全重叠，不可能。
详见 `align_latin_advance.py` 的说明。

## 二、为什么要统一成常量

`snowb-bmf` 给每个字形算 xadvance = 该字自身的步进宽度。
这对西文正确（比例字体），但**中文排版要求全角统一步进**：
不管「一」（窄）还是「國」（宽），步进必须相同，否则宽字间隔过大、窄字挤在一起。

## 三、这个常量该取多少 —— 照搬 3DM 的 adv/记录宽 比例

3DM 的 1,400 个汉字步进**各自唯一**（每 face 一个常量）：

| face | 3DM 汉字 adv | 汉字记录宽中位 | adv/宽 | 我们该写的 scale |
| --- | ---: | ---: | ---: | ---: |
| Chainprinter | 100 | 70 | 1.43 | 记录宽 × 1.43 |
| Ford's Folly | 71 | 41 | 1.73 | 记录宽 × 1.73 |
| UbiGame TMP3 | 95 | 26 | 3.65 | 记录宽 × 3.65 |

三个 face 的汉字「留白比例」差别很大（TMP3 那档接近 3.65，即宽出一倍多），
**不能用一个跨 face 的通用系数**。所以默认按 `--ratio` 直接给该 face 的比例，
或让它自动按「拉丁 adv/宽 ÷ 3DM 的拉丁 adv/宽」等比缩放 3DM 的汉字比例。

## 四、三种取目标值的方式

    # ① 自动：照 3DM 同 face 的汉字比例（推荐）
    python script/fix_cjk_advance.py <in.ffd> <out.ffd> --from-3dm <3DM同face.ffd>

    # ② 直接指定常量（像素，= table4.scale 原值）
    python script/fix_cjk_advance.py <in.ffd> <out.ffd> --adv 87

    # ③ 指定「汉字 adv / 汉字记录宽」比例
    python script/fix_cjk_advance.py <in.ffd> <out.ffd> --ratio 1.43

`--from-3dm` 的做法：读 3DM 同 face 描述符的汉字 adv/记录宽 比例，
按本 face 的汉字记录宽中位换算成绝对像素。

## 五、只改 CJK，拉丁不动

CJK = 汉字、CJK 标点、全角形式。拉丁由 `align_latin_advance.py` 负责。
"""
import argparse
import io
import statistics as st
import struct
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

# 3DM 实测的汉字 adv/记录宽 比例（各 face 不同，不能通用）
RATIO_3DM = {'Chainprinter': 1.43, "Ford's Folly": 1.73, 'UbiGame Text TMP3': 3.65}


def table4_pos(b):
    count = struct.unpack_from('<H', b, 4)[0]
    head = 0x31 + b[0x30]
    return count, head + 2 + (count + 1) * 2 + count * 2 + 6


def codepoints(b):
    count = struct.unpack_from('<H', b, 4)[0]
    p = 0x31 + b[0x30] + 2 + (count + 1) * 2
    return [struct.unpack_from('<H', b, p + i * 2)[0] for i in range(count)]


def records(b):
    count = struct.unpack_from('<H', b, 4)[0]
    start = len(b) - 27 * count
    out = {}
    for i in range(count):
        o = start + i * 27
        cp = struct.unpack_from('<H', b, o)[0]
        xo, yo, w, h = struct.unpack_from('<hhHH', b, o + 19)
        out[cp] = dict(cp=cp, xoff=xo, yoff=yo, w=w, h=h)
    return out


def is_cjk(cp):
    """CJK 汉字 + CJK 标点 + 全角形式 + CJK 扩展 A + 兼容汉字。"""
    return (0x3400 <= cp <= 0x4DBF or 0x4E00 <= cp <= 0x9FFF
            or 0xF900 <= cp <= 0xFAFF or 0x3000 <= cp <= 0x303F
            or 0xFF00 <= cp <= 0xFFEF or 0x20000 <= cp <= 0x2FA1F)


def is_latin(cp):
    if cp < 0x20 or 0x7F <= cp <= 0x9F:
        return False
    return 0x20 <= cp <= 0x24F or 0x2000 <= cp <= 0x206F or 0x20A0 <= cp <= 0x20CF


def main():
    ap = argparse.ArgumentParser(description='统一汉字 xadvance')
    ap.add_argument('src')
    ap.add_argument('out')
    ap.add_argument('--adv', type=float, help='目标 xadvance（像素，= table4.scale 原值）')
    ap.add_argument('--ratio', type=float, help='按「汉字 adv / 汉字记录宽」的目标比例')
    ap.add_argument('--from-3dm', dest='from_3dm',
                    help='照这份 3DM 同 face 描述符的汉字 adv/宽 比例（推荐）')
    ap.add_argument('--all', action='store_true', help='连拉丁一起改（不推荐）')
    args = ap.parse_args()

    b = bytearray(Path(args.src).read_bytes())
    cnt, t4 = table4_pos(b)
    cps = codepoints(b)
    recs = records(b)
    if len(cps) != cnt:
        raise SystemExit('码点表长度异常')

    cjk_w = [recs[cp]['w'] for cp in cps if is_cjk(cp) and recs[cp]['w']]
    if not cjk_w:
        raise SystemExit('这份描述符里没有汉字')
    our_w = st.median(cjk_w)

    if args.adv:
        target = args.adv
        how = '直接指定'
    elif args.ratio:
        target = our_w * args.ratio
        how = '汉字记录宽中位 %.0f × %.3f' % (our_w, args.ratio)
    elif args.from_3dm:
        mb = Path(args.from_3dm).read_bytes()
        mc, mt4 = table4_pos(mb)
        mcps = codepoints(mb)
        mrecs = records(mb)
        mw = [mrecs[cp]['w'] for cp in mcps if is_cjk(cp) and mrecs[cp]['w']]
        if not mw:
            raise SystemExit('%s 里没有汉字' % args.from_3dm)
        # 3DM 的汉字 adv 是常量，取其 adv/记录宽 比例
        m_adv = st.median(mb[mt4 + i * 2 + 1] for i, cp in enumerate(mcps) if is_cjk(cp))
        m_ratio = m_adv / st.median(mw)
        target = our_w * m_ratio
        how = ('3DM 汉字 adv %d / 记录宽 %d = %.3f × 我们汉字宽中位 %.0f'
               % (m_adv, st.median(mw), m_ratio, our_w))
    else:
        raise SystemExit('必须给 --adv、--ratio 或 --from-3dm 之一')

    scale = int(round(target))
    if not (0 < scale < 256):
        raise SystemExit('scale %d 超出 u8 范围' % scale)

    n = 0
    for i, cp in enumerate(cps):
        if args.all or is_cjk(cp):
            b[t4 + i * 2 + 1] = scale
            n += 1

    over = [cp for cp in cps if is_cjk(cp) and recs[cp]['w']
            and recs[cp]['xoff'] + recs[cp]['w'] > scale + 1]

    Path(args.out).write_bytes(bytes(b))
    print('%s' % Path(args.src).name)
    print('  目标由 %s 决定 → xadvance = %d' % (how, scale))
    print('  改 %d 个 CJK 字形；汉字记录宽中位 %.0f，新余量中位 %+d'
          % (n, st.median(cjk_w), scale - st.median(cjk_w)))
    print('  装不下墨迹的汉字 %d 个%s'
          % (len(over), ('：' + ''.join(chr(c) for c in over[:10])) if over else ''))
    print('→ %s（%d 字节，长度不变）' % (args.out, len(b)))


if __name__ == '__main__':
    main()
