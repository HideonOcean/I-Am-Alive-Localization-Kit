# -*- coding: utf-8 -*-
"""把 GOG 汉化译文按键回填进 PS3 loc-int 工作副本（跳过 Credits）。

原理
----
PS3 版是 GOG 版的真子集（31 文件 / 3,461 键）。GOG 汉化译文存在
`localization/csv/CHS/Localization`（Paratranz 三列：键,原文,译文）。
对 PS3 每个 .int 文件（跳过 Credits.int），按「裸键 + 出现次序」匹配 CHS 译文，
覆写 .int 的值（非键值行保留，UTF-16-LE 写回）。

保留规则
--------
- **Credits.int 整文件跳过**（人名/职位不入译文，保持原样）
- PS3 有但 CHS 没有的键 → 保留 PS3 原值（不新增）
- 译文为空的行 → 保留原值

用法
----
    python script/apply_gog_to_ps3.py
    python script/apply_gog_to_ps3.py --intdir temp/ps3_work --csvgog localization/csv/CHS/Localization
"""
import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEY_SUFFIX = re.compile(r"#\d+$")
SKIP_FILES = {"Credits.int"}


def base_key(key):
    return KEY_SUFFIX.sub("", (key or "").strip()).lstrip("﻿")


def read_int(path):
    """返回 (原始行列表, [键值行下标])。"""
    raw = path.read_bytes().decode("utf-16-le")
    lines = raw.split("\r\n")
    idx = [i for i, l in enumerate(lines)
           if l.strip() and not l.strip().startswith(";") and "=" in l]
    return lines, idx


def load_gog_translations(csv_root):
    """{相对文件: {裸键: [译文, ...]}} + {裸键: [原文..]}"""
    trans = {}
    root = Path(csv_root)
    for p in sorted(root.rglob("*.csv")):
        rel = p.relative_to(root).with_suffix(".int")
        rows = list(csv.reader(p.open(encoding="utf-8-sig", newline="")))
        acc = defaultdict(list)
        for r in rows:
            if not r or not r[0].strip():
                continue
            if r[0].strip().lstrip("﻿") in ("键值", "Key", "key"):
                continue
            k = base_key(r[0])
            zh = r[2].strip() if len(r) > 2 else ""
            acc[k].append(zh if zh else None)   # 空译文存 None 表示「不覆盖」
        trans[rel] = acc
    return trans


def apply_file(int_path, gog, stats):
    lines, kvidx = read_int(int_path)
    seen = defaultdict(int)
    changed = 0
    for i in kvidx:
        line = lines[i]
        key, _val = line.split("=", 1)
        key = key.strip()
        n = seen[key]
        seen[key] += 1
        zhs = gog.get(key)
        if not zhs:
            continue                       # PS3 独有/CHS 没有 → 保留
        zh = zhs[n] if n < len(zhs) else None
        if zh is None:
            continue                       # 空译文 → 保留
        lines[i] = key + "=" + zh
        changed += 1
    if changed:
        int_path.write_bytes("\r\n".join(lines).encode("utf-16-le"))
    stats["changed"] += changed
    stats["files"] += 1


def main():
    ap = argparse.ArgumentParser(description="GOG 汉化译文回填 PS3 loc-int 工作副本")
    ap.add_argument("--intdir", default=str(ROOT / "temp/ps3_work"),
                    help="PS3 .int 工作副本目录")
    ap.add_argument("--csvgog", default=str(ROOT / "localization/csv/CHS/Localization"),
                    help="GOG 汉化 CSV 目录")
    args = ap.parse_args()

    int_root = Path(args.intdir)
    gog = load_gog_translations(args.csvgog)
    ints = sorted(int_root.rglob("*.int"))
    stats = {"files": 0, "changed": 0}
    for ip in ints:
        name = ip.name
        if name in SKIP_FILES:
            print("  [跳过] %-40s (Credits 保持原样)" % ip.relative_to(int_root).as_posix())
            continue
        # PS3 .int 相对路径带 Localization 前缀，GOG CSV 根目录本身即 Localization → 去掉
        parts = ip.relative_to(int_root).parts
        if parts and parts[0] == "Localization":
            parts = parts[1:]
        gog_key = Path("/".join(parts)).with_suffix(".int")
        table = gog.get(gog_key, {})
        if not table:
            print("  [警告] GOG 无此文件映射: %s" % gog_key)
            continue
        before = stats["changed"]
        apply_file(ip, table, stats)
        print("  %-40s 已回填 %3d 行" % (ip.relative_to(int_root).as_posix(),
                                        stats["changed"] - before))

    print("\n完成：%d 文件，改写 %d 行（Credits 未动）" % (stats["files"], stats["changed"]))


if __name__ == "__main__":
    main()