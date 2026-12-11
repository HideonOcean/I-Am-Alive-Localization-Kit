# -*- coding: utf-8 -*-
"""
把拉丁字符的 xadvance 对齐英文原版（`package/ENG/UI.umd`）的实际排版宽度。

## 背景一：advance 的真实单位 —— 是 `xadvanceScale` 原值，不除以 2

`table4` 每字形 = `[u8 unk][u8 xadvanceScale]`。

判据是「`xoff + 记录宽 <= advance`」：真正可用的字库必须普遍满足它，
否则相邻字必然重叠。12 个样本（含两个**实机可用**样本）：

| 样本 | `<= scale` | `<= scale/2` |
| --- | ---: | ---: |
| ENG 原版 chain / ford / tmp3 | 100% / 100% / 100% | 1% / 58% / 100% |
| 3DM 中文（实机可用） | 100% / 100% / 100% | 2% / 30% / 100% |
| 哈萨克语（第三方可用） | 100% / 100% / 100% | 1% / 16% / 100% |

3DM 的汉字 `scale=100`、记录宽 70px：按 50 理解则 1,400 字**全部重叠**，不可能。
**故 `advance = scale`。**

⚠ FFDConverter 的 `config.xml` 有 `scaleXadvance="2.0"`，`--fnt2ffd` 会把
`snowb-bmf` 给出的像素步进**乘 2** 写进描述符 —— 这就是「拉丁间隔过大」的根因。

## 背景二：定标必须按「真实文本总宽」，不能用 adv/墨迹宽 中位

最初用「adv / 墨迹宽」的中位数定标，实测**会过冲**：该指标对墨迹宽的分布敏感，
而英文原版 Chainprinter 是**等宽打字机体**（拉丁步进几乎全是 52），
思源却是比例字体，两者的墨迹宽分布并不对应。

改用最有意义的判据 —— **同一批真实 UI 文本，排版后总宽应当相同**：

    k = Σ(ENG 的 adv) / Σ(我们的 adv)      （对语料里每个字符按出现频次累加）

实测同一批英文文本（3,955 条）下，两种口径的差异：

| face | 文本宽 / ENG（改前） | 墨迹宽口径的 k | 文本总宽口径的 k |
| --- | ---: | ---: | ---: |
| Chainprinter | 1.24 | 0.664（→ 0.82，过冲） | **0.81（→ 1.00）** |
| Ford's Folly | 1.21 | 0.919（→ 1.19） | **0.83（→ 1.00）** |
| UbiGame TMP3 | 0.59 | 1.593（→ 0.95） | **1.69（→ 1.00）** |

## 用法

    # 预览（自动用 localization/csv/ENG/Localization 作语料）
    python script/align_latin_advance.py <our.ffd> <eng.ffd> out.ffd --report

    # 应用
    python script/align_latin_advance.py <our.ffd> <eng.ffd> out.ffd

    # 指定语料
    python script/align_latin_advance.py <our.ffd> <eng.ffd> out.ffd --corpus <目录或.csv>

不给 `--corpus` 时自动找 `<项目>/localization/csv/ENG/Localization`；找不到就退回
「adv/墨迹宽 中位」口径并明确提示（那种情况结果偏保守）。

## 三份描述符的配对（文件名与内部 face 名错位，是原版遗留）

| 我们的描述符 | 内部 face | 对应的 ENG 描述符 |
| --- | --- | --- |
| `Ford's_Folly_Latin.ffd` | Chainprinter | `UI_Common_fonts_Ford_s_Folly_Latin.ffd` |
| `UbiGame_Text_TMP3_Latin.ffd` | Ford's Folly | `UI_Common_fonts_UbiGame_Text_TMP3_Latin.ffd` |
| `FLT-MenuSP-Fonts.utx` | UbiGame Text TMP3 | `Textures_FLT-MenuSP-Fonts.utx` |
"""
import argparse
import collections
import csv
import io
import re
import statistics as st
import struct
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CORPUS = ROOT / 'localization/csv/ENG/Localization'


def parse(b):
    """解析描述符 → (count, table4 偏移, 码点表, {cp: record}, {cp: scale})。"""
    if not b or b[0] != 0x05:
        raise ValueError('不是 FFD 描述符（首字节 0x%02X）' % (b[0] if b else -1))
    count = struct.unpack_from('<H', b, 4)[0]
    head = 0x31 + b[0x30]
    p = head + 2 + (count + 1) * 2
    cps = [struct.unpack_from('<H', b, p + i * 2)[0] for i in range(count)]
    t4 = p + count * 2 + 6
    rec_start = len(b) - 27 * count
    rows = {}
    for i in range(count):
        o = rec_start + i * 27
        cp, _page = struct.unpack_from('<HB', b, o)
        u0, v0, u1, v1 = struct.unpack_from('<ffff', b, o + 3)
        xo, yo, w, h = struct.unpack_from('<hhHH', b, o + 19)
        rows[cp] = dict(cp=cp, u0=u0, v0=v0, u1=u1, v1=v1,
                        xoff=xo, yoff=yo, w=w, h=h)
    scale = {cps[i]: b[t4 + i * 2 + 1] for i in range(count)}
    return count, t4, cps, rows, scale


def is_latin(cp):
    """参与对齐的码点：ASCII 可见 + 拉丁补充/扩展 + 通用标点 + 货币。

    CJK 与全角**不参与**（由 fix_cjk_advance.py 负责）。
    """
    if cp < 0x20 or 0x7F <= cp <= 0x9F:
        return False
    return 0x20 <= cp <= 0x24F or 0x2000 <= cp <= 0x206F or 0x20A0 <= cp <= 0x20CF


def load_corpus(path):
    """读语料，返回字符频次 Counter（只统计拉丁）。去标签、去空行。

    ⚠ **空格必须计入**：它是最高频字符，且英文原版的空格步进明显更宽
    （ENG 52 / 3DM 30 on Chainprinter）。漏掉它会让定标结果系统性偏窄。
    """
    freq = collections.Counter()
    p = Path(path)
    files = []
    if p.is_dir():
        files = sorted(p.rglob('*.csv'))
    elif p.exists():
        files = [p]
    for f in files:
        try:
            with f.open(encoding='utf-8-sig', newline='') as fh:
                for row in csv.reader(fh):
                    if len(row) < 2:
                        continue
                    s = re.sub(r'<[^>]*>', '', row[1])   # 去 Scaleform 标记
                    for ch in s:
                        cp = ord(ch)
                        if is_latin(cp):
                            freq[cp] += 1
        except (OSError, UnicodeError, csv.Error):
            continue
    return freq, len(files)


def main():
    ap = argparse.ArgumentParser(description='把拉丁 xadvance 对齐英文原版的实际排版宽度')
    ap.add_argument('src', help='我们的描述符')
    ap.add_argument('eng', help='对应的英文原版描述符')
    ap.add_argument('out', help='输出描述符')
    ap.add_argument('--corpus', help='语料文件或目录（默认 localization/csv/ENG/Localization）')
    ap.add_argument('--report', action='store_true', help='只打印，不写文件')
    args = ap.parse_args()

    b = bytearray(Path(args.src).read_bytes())
    cs, t4s, cps_s, rows_s, scale_s = parse(b)
    eb = Path(args.eng).read_bytes()
    ce, _t4e, _cps_e, rows_e, scale_e = parse(eb)

    print('%s   count=%d' % (Path(args.src).name, cs))
    print('  ENG %s   count=%d' % (Path(args.eng).name, ce))

    corpus = Path(args.corpus) if args.corpus else DEFAULT_CORPUS
    freq, nfiles = load_corpus(corpus) if corpus.exists() else (collections.Counter(), 0)

    # 语料口径只需要「两边都有这个码点且步进非 0」，不要求有墨迹
    # （空格这类无墨迹字形同样参与，且它往往是最高频字符）
    usable = [cp for cp in cps_s
              if cp in rows_e and is_latin(cp) and scale_e.get(cp) and scale_s.get(cp)]
    # 墨迹口径的样本集（退回时用）
    sample = [cp for cp in usable
              if rows_s[cp]['w'] >= 2 and rows_e[cp]['w'] >= 2]

    weighted = [(cp, freq[cp]) for cp in usable if freq.get(cp)]
    if weighted:
        # 按真实文本频次加权 —— 这就是「同样文字排版后总宽相同」的口径
        sum_e = sum(scale_e[cp] * n for cp, n in weighted)
        sum_s = sum(scale_s[cp] * n for cp, n in weighted)
        k = sum_e / sum_s
        basis = '真实语料 %d 个文件、%d 个拉丁字符' % (nfiles, sum(n for _, n in weighted))
        cur = sum_s / sum_e
    else:
        ratio_e = st.median(scale_e[cp] / rows_e[cp]['w'] for cp in sample)
        ratio_s = st.median(scale_s[cp] / rows_s[cp]['w'] for cp in sample)
        k = ratio_e / ratio_s
        basis = '⚠ 无可用语料，退回 adv/墨迹宽 中位口径（结果偏保守）'
        cur = ratio_s / ratio_e

    print('  定标口径：%s' % basis)
    print('  当前文本总宽 / ENG = %.3f  → 缩放系数 k = %.4f' % (cur, k))
    print()

    new = {}
    floor_note = []
    for cp in cps_s:
        if not is_latin(cp):
            continue
        v = max(1, min(255, int(round(scale_s[cp] * k))))
        # 保证包含性：步进至少要装得下 xoff + 墨迹宽，否则该字会压到右邻字。
        # 英文原版的每个字形都满足这条，我们照做。
        r = rows_s.get(cp)
        if r and r['w'] and v < r['xoff'] + r['w']:
            if v != r['xoff'] + r['w']:
                floor_note.append((cp, v, r['xoff'] + r['w']))
            v = min(255, r['xoff'] + r['w'])
        new[cp] = v

    print('  %4s %-2s | %-18s | %s' % ('cp', 'ch', '旧 → 新 (Δ)', '记录宽 / 新余量'))
    shown = sorted(new, key=lambda c: -abs(new[c] - scale_s[c]))[:16]
    for cp in shown:
        ch = chr(cp) if 0x20 < cp < 0x7F else '.'
        w = rows_s[cp]['w'] if cp in rows_s else 0
        print('  %4X %-2s | %3d → %3d (%+4d) | %3d / %+4d'
              % (cp, ch, scale_s[cp], new[cp], new[cp] - scale_s[cp], w, new[cp] - w))
    if len(new) > len(shown):
        print('  …（共改 %d 个拉丁码点）' % len(new))

    print()
    if weighted:
        after = (sum(new[cp] * n for cp, n in weighted if cp in new)
                 / sum(scale_e[cp] * n for cp, n in weighted))
        print('  真实文本总宽 / ENG：%.3f → %.3f（目标 1.000）' % (cur, after))
    if floor_note:
        print('  为保证不重叠而抬高下限：%s'
              % '、'.join('%r %d→%d' % (chr(cp), a, bb) for cp, a, bb in floor_note))

    over_new = [cp for cp in new if cp in rows_s and rows_s[cp]['w']
                and rows_s[cp]['xoff'] + rows_s[cp]['w'] > new[cp] + 1]
    over_old = [cp for cp in new if cp in rows_s and rows_s[cp]['w']
                and rows_s[cp]['xoff'] + rows_s[cp]['w'] > scale_s[cp] + 1]
    print('  装不下墨迹的字形：改前 %d → 改后 %d%s'
          % (len(over_old), len(over_new),
             ('（' + ''.join(chr(c) for c in over_new[:10]) + '）') if over_new else ''))

    if args.report:
        print('\n（--report 模式，未写文件）')
        return

    for i, cp in enumerate(cps_s):
        if cp in new:
            b[t4s + i * 2 + 1] = new[cp]
    Path(args.out).write_bytes(bytes(b))
    print('\n→ %s（%d 字节，长度不变）' % (args.out, len(b)))


if __name__ == '__main__':
    main()
