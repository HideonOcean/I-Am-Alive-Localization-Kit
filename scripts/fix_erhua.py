# -*- coding: utf-8 -*-
"""批量清除儿化音与北方口语（validate.py 判 error 的那一类）。

为什么需要它
------------
译者在逐行翻译时很容易顺手写出「这儿 / 那儿 / 哪儿 / 玩意儿」——这些在口语里
很自然，但本项目硬性要求**中性普通话**。`validate.py` 会把它们判为 error，
逐个人工改又慢又容易漏。

本脚本只做**字面替换**，不做语义改写：
   这儿→这里   那儿→那里   哪儿→哪里   事儿→事   玩意儿→东西
   一会儿→一会  一点儿→一点  点儿→点  劲儿→劲   地儿→地方
   味儿→味道    声儿→声音    活儿→活   宝贝儿→宝贝  大伙儿→大家
   咱们→我们    咱俩→我们俩  没事儿→没事

⚠ **不动真语素里的「儿」**：孤儿 / 婴儿 / 儿子 / 女儿 / 儿童 / 儿歌
   这些「儿」是实义音节，替换表里不包含它们，所以不会被误伤。

用法
----
    python script/fix_erhua.py                    # 扫全目录，改完报告
    python script/fix_erhua.py --report           # 只报告，不改
    python script/fix_erhua.py <某个.csv>          # 只处理一个文件
"""
import argparse
import csv
import io
import os
import sys
from pathlib import Path

if hasattr(sys.stdout, "buffer") and not isinstance(sys.stdout, io.TextIOWrapper):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8",
                                  errors="replace")

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DIR = ROOT / "localization/csv/CHS/Localization"

# 长的放前面，避免「一点儿」先被「点儿」吃掉
REPL = [
    ("玩意儿", "东西"), ("没事儿", "没事"), ("一会儿", "一会"),
    ("待会儿", "待会"), ("这会儿", "这会"), ("那会儿", "那会"),
    ("一点儿", "一点"), ("宝贝儿", "宝贝"), ("大伙儿", "大家"),
    ("咱们", "我们"), ("咱俩", "我们俩"), ("自个儿", "自己"),
    ("这儿", "这里"), ("那儿", "那里"), ("哪儿", "哪里"),
    ("点儿", "点"), ("劲儿", "劲"), ("地儿", "地方"),
    ("味儿", "味道"), ("声儿", "声音"), ("活儿", "活"),
    ("得嘞", "好的"), ("成嘞", "好的"),
]

# 真语素保护：这些词里的「儿」不能动（替换表本身已不含，此处仅注释说明）


def process(path, report_only=False):
    rows = list(csv.reader(path.open(encoding="utf-8-sig")))
    if not rows:
        return 0
    hits = []
    n = 0
    for r in rows[1:]:
        if len(r) < 3 or not r[2]:
            continue
        t = orig = r[2]
        for a, b in REPL:
            if a in t:
                hits.append((r[0], a, b))
                t = t.replace(a, b)
                n += 1
        if t != orig:
            r[2] = t
    if n and not report_only:
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, lineterminator="\r\n")
            w.writerows(rows)
    return n, hits


def main():
    ap = argparse.ArgumentParser(description="批量清除儿化音与北方口语")
    ap.add_argument("path", nargs="?", default=str(DEFAULT_DIR))
    ap.add_argument("--report", action="store_true", help="只报告，不改文件")
    args = ap.parse_args()

    target = Path(args.path)
    files = ([target] if target.is_file()
             else sorted(p for p in target.rglob("*.csv")))

    total = 0
    for p in files:
        n, hits = process(p, args.report)
        if n:
            total += n
            name = p.name if target.is_file() else str(p.relative_to(target))
            print("%-48s %3d 处" % (name, n))
            if args.report:
                seen = set()
                for key, a, b in hits:
                    if (a, b) in seen:
                        continue
                    seen.add((a, b))
                    print("     %s → %s  (例: %s)" % (a, b, key))

    if total == 0:
        print("未发现儿化音/北方口语。")
    else:
        print("\n合计 %d 处%s" % (total, "（未改动，--report）" if args.report else "已修正"))


if __name__ == "__main__":
    main()
