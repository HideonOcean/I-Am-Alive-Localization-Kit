# -*- coding: utf-8 -*-
"""字库覆盖率与字符集审计：CHS 译文实际用字 vs UI.umd 三档字库。

输出三类信息：
  1. 译文实际用字（按 CSV 译文列，去重）
  2. 三档描述符各自的码点集，以及译文用字的缺字（必须为 0）
  3. 字库里**译文用不到**的码点 —— 供决定是否收缩字符集

用法：
    python script/check_font_coverage.py
    python script/check_font_coverage.py --ui package_out/CHS/update/UI.umd
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'script'))

import analyze_font as af          # noqa: E402
import pack_uef                    # noqa: E402
from rebuild_fonts import csv_charset  # noqa: E402

FACES = [
    ('chain', "UI\\Common\\fonts\\Ford's_Folly_Latin.ffd"),
    ('ford', "UI\\Common\\fonts\\UbiGame_Text_TMP3_Latin.ffd"),
    ('tmp3', 'Textures\\FLT-MenuSP-Fonts.utx'),
]
CAPACITY = {'tmp3': 1611}          # 1024x1024 单页实测上限（二分实测）


def face_codepoints(data):
    entries = {n: (o, s) for n, o, s in pack_uef.parse(data)['entries']}
    out = {}
    for tag, name in FACES:
        off, size = entries[name]
        out[tag] = set(af.parse_descriptor(data[off:off + size])['codepoints'])
    return out


def main():
    ap = argparse.ArgumentParser(description='字库覆盖率审计')
    ap.add_argument('--ui', default=str(ROOT / 'package_out/CHS/update/UI.umd'))
    ap.add_argument('--csv-root', default=str(ROOT / 'localization/csv/CHS/Localization'))
    args = ap.parse_args()

    ui = Path(args.ui)
    if not ui.is_file():
        raise SystemExit('找不到 %s' % ui)

    chs, rows = csv_charset(args.csv_root)
    need = {ord(c) for c in chs}
    data = ui.read_bytes()
    faces = face_codepoints(data)
    union = set().union(*faces.values())

    print('UI.umd            %s（%d 字节）' % (ui, len(data)))
    print('CSV 译文          %d 行 / 去重 %d 字' % (rows, len(need)))
    print()

    print('%-6s %8s %8s %s' % ('face', '码点', '缺字', '状态'))
    ok = True
    for tag, _name in FACES:
        missing = need - faces[tag]
        ok = ok and not missing
        print('%-6s %8d %8d %s' % (tag, len(faces[tag]), len(missing),
                                   'OK' if not missing else '缺 ' +
                                   ''.join(chr(c) for c in sorted(missing))[:40]))
    print()

    print('三档并集          %d 码点' % len(union))
    if 'tmp3' in CAPACITY:
        used = len(faces['tmp3'])
        print('tmp3 容量         %d / %d，余 %d'
              % (used, CAPACITY['tmp3'], CAPACITY['tmp3'] - used))

    unused = union - need
    if unused:
        groups = {}
        for cp in sorted(unused):
            groups.setdefault('CJK' if 0x4E00 <= cp <= 0x9FFF else '其它', []).append(cp)
        print()
        print('译文用不到的字    %d 个' % len(unused))
        for label, cps in groups.items():
            print('  %-4s %3d  %s' % (label, len(cps),
                                      ''.join(chr(c) for c in cps)))

    print()
    print('结论：%s' % ('三档均覆盖全部译文用字' if ok else '存在缺字，需重建字库'))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
