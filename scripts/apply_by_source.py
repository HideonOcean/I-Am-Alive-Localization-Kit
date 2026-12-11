# -*- coding: utf-8 -*-
"""按「原文」回填译文（而不是按 key）—— 适用于同文异键极多的文件。

为什么需要它
------------
`Barks.csv` 1,719 行里只有 692 条不重复原文，大量台词分给多个角色
（`AI_BUL_S1_...` / `AI_BUL_T3_...` 说同一句话）。按键逐条翻译等于重复劳动，
而且极易出现「同一句话两种译文」——这正好是一校要查的「同文异键」。

按原文回填一次写完全部同文行，译名天然一致。

用法
----
    python script/apply_by_source.py Barks.csv <json>

json 形如 {"原文": "译文", ...}。译文为空的行保持原样。

参数
----
    --base DIR   基准目录（默认 localization/csv/CHS/Localization）
    --report     只报告覆盖率，不写文件
"""
import argparse
import csv
import io
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "buffer") and not isinstance(sys.stdout, io.TextIOWrapper):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8",
                                  errors="replace")

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BASE = ROOT / "localization/csv/CHS/Localization"


def main():
    ap = argparse.ArgumentParser(description="按原文回填译文")
    ap.add_argument("relpath")
    ap.add_argument("jsonfile")
    ap.add_argument("--base", default=str(DEFAULT_BASE))
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()

    path = Path(args.base) / args.relpath
    if not path.exists():
        raise SystemExit("找不到 %s" % path)
    table = json.loads(Path(args.jsonfile).read_text(encoding="utf-8"))

    rows = list(csv.reader(path.open(encoding="utf-8-sig")))
    header, body = rows[0], rows[1:]

    filled = missing = 0
    missing_samples = []
    for row in body:
        if len(row) < 3:
            continue
        src = row[1]
        if src in table and table[src]:
            if len(row) < 4:
                row.extend([""] * (4 - len(row)))
            row[2] = table[src]
            filled += 1
        elif not row[2].strip():
            missing += 1
            if len(missing_samples) < 8 and src not in table:
                missing_samples.append(src[:70])

    if not args.report:
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, lineterminator="\r\n")
            w.writerow(header)
            w.writerows(body)

    print("%-28s 填入 %4d | 仍缺 %4d%s"
          % (args.relpath, filled, missing, "（未写文件）" if args.report else ""))
    if missing_samples:
        print("  未覆盖示例：")
        for s in missing_samples:
            print("    %r" % s)


if __name__ == "__main__":
    main()
