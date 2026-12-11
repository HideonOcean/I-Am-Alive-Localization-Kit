# -*- coding: utf-8 -*-
"""
统计 localization/txt/CHS 出现过的全部字符 —— 用于重新制作汉字字库。

字库（UI.umd 的 `FLT-MenuSP-Default.utx` + 3 份描述符）是按译文用字**子集烘焙**
的静态位图字库。改译文后必须重新统计用字，否则集外字符会显示为豆腐块。
本脚本就是「重烘焙第一步：确定码点集」的工具。

统计口径：
  · 只统计 `键=值` 里的**值**（译文），不含键名与 `;` 注释
  · 按 Unicode 分类：CJK 汉字 / CJK 标点 / 全角 / 拉丁 / 数字 / ASCII 标点 / 符号 / 其它
  · 按码点升序给出完整字符表（可直接喂给栅格化工具）

用法：
    python script/scan_charset.py
    python script/scan_charset.py --lang CHS --out localization/字符集清单.md
    # 直出可喂栅格化工具的字符集文件（并可选并回英文原版码点）
    python script/scan_charset.py --emit localization/charset_chs.txt
    python script/scan_charset.py --emit localization/charset_union.txt --with-eng
"""
import argparse
import collections
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TXT_ROOT = ROOT / 'localization' / 'txt'
DEFAULT_OUT = ROOT / 'localization' / '字符集清单.md'


def iter_values(lang_dir):
    """逐行读 `键=值`，产出值字符串。"""
    for path in sorted(Path(lang_dir).rglob('*.txt')):
        for line in path.read_text(encoding='utf-8').splitlines():
            s = line.strip()
            if not s or s.startswith(';') or '=' not in s:
                continue
            yield s.split('=', 1)[1]


def classify(ch):
    cp = ord(ch)
    if 0x4E00 <= cp <= 0x9FFF:
        return 'CJK 汉字（基本区）'
    if 0x3400 <= cp <= 0x4DBF:
        return 'CJK 汉字（扩展 A）'
    if 0xF900 <= cp <= 0xFAFF:
        return 'CJK 兼容汉字'
    if 0x3000 <= cp <= 0x303F:
        return 'CJK 标点'
    if 0xFF00 <= cp <= 0xFFEF:
        return '全角字符'
    if 0x3040 <= cp <= 0x30FF:
        return '假名'
    if ch.isascii():
        if ch.isalpha():
            return '拉丁字母（ASCII）'
        if ch.isdigit():
            return '数字（ASCII）'
        if ch == ' ':
            return '空格'
        return 'ASCII 标点/符号'
    if unicodedata.category(ch).startswith('L'):
        return '其它字母（带音标拉丁等）'
    if unicodedata.category(ch).startswith('N'):
        return '其它数字'
    if unicodedata.category(ch).startswith('P'):
        return '其它标点'
    if unicodedata.category(ch).startswith('S'):
        return '符号（货币/数学/箭头等）'
    if unicodedata.category(ch).startswith('Z'):
        return '空白/分隔'
    return '控制/格式字符'


ENG_DESCRIPTORS = [
    'UI_Common_fonts_Ford_s_Folly_Latin.ffd',
    'UI_Common_fonts_UbiGame_Text_TMP3_Latin.ffd',
    'Textures_FLT-MenuSP-Fonts.utx',
]


def eng_codepoints():
    """英文原版三份描述符的码点并集（可能缺失，缺失时返回空集）。"""
    import struct
    root = ROOT / 'package_out' / 'ENG' / 'UI_entries'
    cps = set()
    for name in ENG_DESCRIPTORS:
        p = root / name
        if not p.exists():
            continue
        b = p.read_bytes()
        if not b or b[0] != 0x05:
            continue
        count = struct.unpack_from('<H', b, 4)[0]
        name_len = b[0x30]
        q = 0x31 + name_len + 2 + (count + 1) * 2
        for i in range(count):
            cps.add(struct.unpack_from('<H', b, q + i * 2)[0])
    return cps


def main():
    ap = argparse.ArgumentParser(description='统计译文用字（用于重建字库）')
    ap.add_argument('--lang', default='CHS')
    ap.add_argument('--out', default=str(DEFAULT_OUT))
    ap.add_argument('--emit', metavar='PATH',
                    help='额外写出纯字符集文件（每字符一次，按码点升序），可直接喂 snowb-bmf')
    ap.add_argument('--with-eng', action='store_true',
                    help='--emit 时并回英文原版三份描述符的码点')
    args = ap.parse_args()

    src = TXT_ROOT / args.lang
    if not src.exists():
        sys.exit('找不到 %s（先跑 script/export_txt.py）' % src)

    counter = collections.Counter()
    per_file = {}
    total_chars = total_lines = 0

    for path in sorted(src.rglob('*.txt')):
        rel = path.relative_to(src).as_posix()
        n = c = 0
        for line in path.read_text(encoding='utf-8').splitlines():
            s = line.strip()
            if not s or s.startswith(';') or '=' not in s:
                continue
            v = s.split('=', 1)[1]
            n += 1
            c += len(v)
            counter.update(v)
        per_file[rel] = (n, c)
        total_lines += n
        total_chars += c

    if not counter:
        sys.exit('没有读到任何译文')

    cats = collections.defaultdict(list)
    for ch, n in counter.items():
        cats[classify(ch)].append((ch, n))
    order = sorted(cats.items(), key=lambda kv: -sum(n for _, n in kv[1]))
    all_sorted = sorted(counter)

    L = []
    a = L.append
    a('# %s 译文用字清单' % args.lang)
    a('')
    a('> 由 `script/scan_charset.py` 自动生成，勿手改。')
    a('> 用途：重建 UI 字库（`Default.utx` + 3 份描述符）前确定码点集。')
    a('')
    a('## 总览')
    a('')
    a('| 项 | 值 |')
    a('| --- | --- |')
    a('| 源目录 | `localization/txt/%s` |' % args.lang)
    a('| 文件数 | %d |' % len(per_file))
    a('| 条目数 | %d |' % total_lines)
    a('| 字符总数（字次） | %d |' % total_chars)
    a('| **去重字符数** | **%d** |' % len(counter))
    a('| 码点范围 | `U+%04X` .. `U+%04X` |' % (ord(all_sorted[0]), ord(all_sorted[-1])))
    a('')

    a('## 按类别汇总')
    a('')
    a('| 类别 | 唯一字符数 | 字次 |')
    a('| --- | ---: | ---: |')
    for name, items in order:
        a('| %s | %d | %d |' % (name, len(items), sum(n for _, n in items)))
    a('| **合计** | **%d** | **%d** |' % (len(counter), total_chars))
    a('')

    han = cats.get('CJK 汉字（基本区）', [])
    if han:
        hs = sorted(han)
        a('## 汉字明细（%d 个，按码点升序）' % len(hs))
        a('')
        a('```')
        row = []
        for ch, _ in hs:
            row.append(ch)
            if len(row) == 40:
                a(''.join(row))
                row = []
        if row:
            a(''.join(row))
        a('```')
        a('')
        a('- 码点区间 `U+%04X` .. `U+%04X`' % (ord(hs[0][0]), ord(hs[-1][0])))
        a('')

    a('## 全部字符（按码点升序，%d 个）' % len(all_sorted))
    a('')
    a('```')
    a(''.join(all_sorted))
    a('```')
    a('')

    a('## 完整码点表')
    a('')
    a('| # | 字符 | 码点 | 次数 | 类别 | Unicode 名称 |')
    a('| ---: | --- | --- | ---: | --- | --- |')
    for i, ch in enumerate(all_sorted, 1):
        try:
            uname = unicodedata.name(ch)
        except ValueError:
            uname = '(无名称)'
        shown = ch if ch.isprintable() and ch != '|' else '␣'
        a('| %d | `%s` | U+%04X | %d | %s | %s |' % (
            i, shown, ord(ch), counter[ch], classify(ch), uname))
    a('')

    a('## 按文件统计')
    a('')
    a('| 文件 | 条目 | 字符数 |')
    a('| --- | ---: | ---: |')
    for rel in sorted(per_file):
        n, c = per_file[rel]
        a('| `%s` | %d | %d |' % (rel, n, c))
    a('')

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text('\n'.join(L) + '\n', encoding='utf-8')

    print('已写出 %s' % out)
    print('  文件 %d，条目 %d，字次 %d，去重字符 %d'
          % (len(per_file), total_lines, total_chars, len(counter)))
    for name, items in order:
        print('    %-24s %4d 个' % (name, len(items)))

    if args.emit:
        final = {ord(c) for c in counter}
        eng = set()
        if args.with_eng:
            eng = eng_codepoints()
            final |= eng
        # 过滤控制字符（栅格化工具也会过滤，这里先剔掉以免误导）
        final = {cp for cp in final if cp >= 0x20 and not (0x7f <= cp <= 0x9f)}
        txt = ''.join(chr(cp) for cp in sorted(final))
        ep = Path(args.emit)
        ep.parent.mkdir(parents=True, exist_ok=True)
        # 用 UTF-8 BOM，避免 Windows 工具误判编码
        ep.write_text(txt, encoding='utf-8-sig')
        print('已写出字符集 %s' % ep)
        print('  译文 %d 字符' % len(counter))
        if args.with_eng:
            print('  英文原版 %d 字符（并集新增 %d）' % (len(eng), len(final) - len(counter)))
        print('  → 最终 %d 码点' % len(final))


if __name__ == '__main__':
    main()
