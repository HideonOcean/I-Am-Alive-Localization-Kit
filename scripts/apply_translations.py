# -*- coding: utf-8 -*-
"""把「键 → 译文」写进四列本地化 CSV 的译文列（按 key 定位，行内顺序不敏感）。

为什么需要它
------------
译文来源是 agent 逐行判断的结果，通常以 JSON 形式给出。手工往 CSV 里贴容易错位，
尤其是**同名键跨段重复**的文件（`Achievements.csv` 的 `[Title]/[Description]/[Popup]`
三段都有 `__PC__ACH1..14`）。

JSON 的两种写法
---------------
    {"EP0": "1 - 归途"}                        —— 该 key 的每一行都用同一译文
    {"__PC__ACH1": ["标题", "描述", "弹窗"]}    —— 按该 key 的出现次序依次取值

⚠ **同名键必须用列表形式**：按键名建 dict 会把三处写成同一个值。
⚠ **同键也可能异义**（`Menus.csv` 的 `WarningBody` 出现 3 次，语义各不相同），
   这种必须逐行给不同译文，否则一校的「标签被改 / 语义不符」会报出来。

用法
----
    python script/apply_translations.py <相对 CHS 的 csv> <json> [--base DIR] [--overwrite]

    # 默认基准目录
    #   localization/csv/CHS/Localization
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

import re
KEY_SUFFIX = re.compile(r"#\d+$")


def base_key(key):
    """`Name#17` → `Name`（重复键唯一化后缀，见 script/normalize_keys.py）。"""
    return KEY_SUFFIX.sub("", (key or "").strip())


def main():
    ap = argparse.ArgumentParser(description="按 key 回填译文")
    ap.add_argument("relpath", help="相对 CHS 目录的 csv 路径")
    ap.add_argument("jsonfile", help="key → 译文 的 JSON")
    ap.add_argument("--base", default=str(DEFAULT_BASE))
    ap.add_argument("--overwrite", action="store_true", help="覆盖已有译文")
    args = ap.parse_args()

    path = Path(args.base) / args.relpath
    if not path.exists():
        raise SystemExit("找不到 %s" % path)
    table = json.loads(Path(args.jsonfile).read_text(encoding="utf-8"))

    with path.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))
    header, body = rows[0], rows[1:]

    filled = missing = skipped = 0
    seen = set()
    order = {}
    for row in body:
        if not row:
            continue
        key = row[0]
        # CSV 侧的重复键带 `#行号` 后缀，JSON 里通常写裸键 → 两种都认
        if key in table:
            lookup = key
        elif base_key(key) in table:
            lookup = base_key(key)
        else:
            missing += 1
            continue
        seen.add(lookup)
        val = table[lookup]
        # 出现次序按裸键统计：`Name#2` / `Name#5` 都算 `Name` 的第 1/2 次
        idx = order.get(lookup, 0)
        order[lookup] = idx + 1
        if isinstance(val, (list, tuple)):
            if idx >= len(val):
                missing += 1
                continue
            trs = val[idx]
        else:
            trs = val
        if not trs:
            continue
        if len(row) > 2 and row[2].strip() and not args.overwrite:
            skipped += 1
            continue
        while len(row) < 4:
            row.append("")
        row[2] = trs
        filled += 1

    unknown = len(set(table) - seen)
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh, lineterminator="\r\n")
        w.writerow(header)
        w.writerows(body)

    print("%-46s 填入 %3d | 表中未翻译 %3d | 已有译文跳过 %d | JSON 多余键 %d"
          % (args.relpath, filled, missing, skipped, unknown))
    if unknown:
        print("  多余键示例: %s" % list(set(table) - seen)[:5])


if __name__ == "__main__":
    main()
