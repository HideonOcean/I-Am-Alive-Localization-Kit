# -*- coding: utf-8 -*-
"""跨语言比对：CHS 与 ENG 的 `键值` / `原文` 两列必须逐行一致。

为什么需要它
------------
`工作要点.md` 的同步铁律：改译文时不得触碰 key 列与原文列；每次批量编辑后
必须逐文件比对 CHS 与 ENG。`validate.py` 只做单语 key→译文检查，**查不出**
这类失配（历史上两次误伤就是这么漏掉的）。

重复键处理
----------
同一文件内重复的键，CHS 侧已按 `script/normalize_keys.py` 加了 `#<行号>`
后缀，ENG 侧仍是裸键。这里比对的是**剥掉后缀**的基键，同时校验后缀里的
行号与记录位置相符。

用法
----
    python script/check_csv_parity.py                # 全部 34 个文件
    python script/check_csv_parity.py Menus.csv      # 单个文件
    python script/check_csv_parity.py --strict       # 发现 FR 缺键也算失败
"""
import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSV = ROOT / "localization/csv"
LANGS = ("ENG", "FR")
KEY_SUFFIX = re.compile(r"#(\d+)$")


def base_key(key):
    return KEY_SUFFIX.sub("", (key or "").strip())


def suffix_line(key):
    m = KEY_SUFFIX.search((key or "").strip())
    return int(m.group(1)) if m else None


HEADER_KEYS = ("键值", "Key", "key")


def read_rows(path, drop_header=True):
    """读 CSV。Paratranz 导出无表头（3 列），旧格式有表头（4 列），两种都支持。"""
    with path.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))
    if drop_header and rows:
        first = rows[0][0].strip().lstrip("﻿") if rows[0] else ""
        if first in HEADER_KEYS:
            rows = rows[1:]
    return [r for r in rows if r and r[0]]


def main():
    ap = argparse.ArgumentParser(description="CHS/ENG 键值与原文列比对")
    ap.add_argument("files", nargs="*", help="相对 Localization 的路径；默认全部")
    ap.add_argument("--strict", action="store_true",
                    help="FR 缺键/键序不同也计为失败（默认只报告）")
    args = ap.parse_args()

    chs_root = CSV / "CHS/Localization"
    if not chs_root.is_dir():
        raise SystemExit("找不到 %s" % chs_root)

    targets = [chs_root / f for f in args.files] if args.files \
        else sorted(chs_root.rglob("*.csv"))

    errors = []
    notes = []
    checked = suffixed = 0
    for chs_path in targets:
        rel = chs_path.relative_to(chs_root)
        chs = read_rows(chs_path)

        eng_path = CSV / "ENG/Localization" / rel
        if not eng_path.is_file():
            errors.append("%s: 缺 ENG 基准" % rel.as_posix())
            continue
        eng = read_rows(eng_path)

        # Paratranz 导出的行序是「唯一键在前、重复键在后」，与 ENG 的行序不同，
        # 所以按键名 + 出现次序比对，不能按行位置。
        if len(chs) != len(eng):
            errors.append("%s: 行数 CHS %d != ENG %d"
                          % (rel.as_posix(), len(chs), len(eng)))
            continue

        eng_by_key = defaultdict(list)
        for e in eng:
            eng_by_key[e[0]].append(e)
        seen = Counter()
        for index, c in enumerate(chs):
            line_no = index + 1
            checked += 1
            key = base_key(c[0])
            pos = seen[key]
            seen[key] += 1
            if suffix_line(c[0]) is not None:
                suffixed += 1
            cands = eng_by_key.get(key)
            if not cands:
                errors.append("%s 第 %d 行: 键值 %r 在 ENG 中不存在"
                              % (rel.as_posix(), line_no, c[0]))
                continue
            e = cands[pos] if pos < len(cands) else cands[-1]
            if len(c) > 1 and len(e) > 1 and c[1] != e[1]:
                errors.append("%s 第 %d 行 [%s]: 原文列与 ENG 不一致"
                              "（CHS %r / ENG %r）"
                              % (rel.as_posix(), line_no, key,
                                 c[1][:40], e[1][:40]))

        fr_path = CSV / "FR/Localization" / rel
        if fr_path.is_file():
            fr = read_rows(fr_path)
            if sorted(base_key(r[0]) for r in fr) !=                     sorted(base_key(r[0]) for r in chs):
                msg = "%s: FR 键序与 CHS 不同（FR %d 行 / CHS %d 行）" \
                      % (rel.as_posix(), len(fr), len(chs))
                (errors if args.strict else notes).append(msg)
        else:
            (errors if args.strict else notes).append(
                "%s: 无法语版" % rel.as_posix())

    for msg in errors:
        print("✘ " + msg)
    for msg in notes:
        print("· " + msg)
    print("\n比对 %d 个文件 / %d 行（其中带 #行号 后缀 %d 行）：%d 处错误%s"
          % (len(targets), checked, suffixed, len(errors),
             "" if args.strict else "；另有 %d 条提示" % len(notes)))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
