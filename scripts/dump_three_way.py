# -*- coding: utf-8 -*-
"""导出「英文基准 / 中文译文 / 法语参考」三栏对照，供逐行二校使用。

为什么需要它
------------
二校要求「以英文为基准、法语为语意参考，逐行判断」。终端里并排看三语最直观，
但 CSV 里三份文件靠 key 关联，手工拼容易错位。本脚本按 key 对齐输出。

用法
----
    python script/dump_three_way.py <相对 CHS 的 csv>            # 全部行
    python script/dump_three_way.py <csv> --from 10 --to 30       # 只导 10-30 行
    python script/dump_three_way.py <csv> --only-missing-fr       # 只导法语缺键的行
    python script/dump_three_way.py <csv> --suspicious            # 只导可疑行

`--suspicious` 的判据（都只是**待查**，不是判定）：
  · 中文比英文短很多（长度比 < 0.30）
  · 译文里还有成段拉丁字母
  · 英文有数字而中文没有数字（漏译数字）
  · 英文有否定词（not/no/never/don't）而中文无否定词
"""
import argparse
import csv
import io
import os
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "buffer") and not isinstance(sys.stdout, io.TextIOWrapper):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8",
                                  errors="replace")

ROOT = Path(__file__).resolve().parent.parent
CHS = ROOT / "localization/csv/CHS/Localization"
ENG = ROOT / "localization/csv/ENG/Localization"
FR = ROOT / "localization/csv/FR/Localization"

CJK = re.compile(r"[㐀-䶿一-鿿豈-﫿]")
LATIN_RUN = re.compile(r"[A-Za-z]{3,}")
TAG = re.compile(r"<[^>]*>")
NEG_EN = re.compile(r"\b(not|no|never|don't|doesn't|didn't|can't|won't|isn't|aren't|wasn't|weren't|cannot|nobody|nothing|none)\b", re.I)
NEG_ZH = re.compile(r"[不没别无非未否]")
NUM = re.compile(r"\d")


KEY_SUFFIX = re.compile(r"#\d+$")


def base_key(key):
    """`Name#17` → `Name`；参考表（ENG/FR）本来就是裸键。"""
    return KEY_SUFFIX.sub("", (key or "").strip())


def load(path, key_col=0, text_col=2):
    """裸键 → 按出现次序排列的文本列表（参考表里同一个键也可能重复）。"""
    if not path.exists():
        return {}
    out = {}
    with path.open(encoding="utf-8-sig", newline="") as fh:
        for i, row in enumerate(csv.reader(fh)):
            if i == 0 or len(row) <= text_col:
                continue
            k = base_key(row[key_col])
            if k:
                out.setdefault(k, []).append(row[text_col])
    return out


def main():
    ap = argparse.ArgumentParser(description="三栏对照导出")
    ap.add_argument("relpath", help="相对 CHS 目录的 csv 路径")
    ap.add_argument("--from", dest="start", type=int, default=1)
    ap.add_argument("--to", dest="end", type=int, default=10 ** 9)
    ap.add_argument("--suspicious", action="store_true")
    ap.add_argument("--only-keys", default=None, help="逗号分隔的 key 列表")
    ap.add_argument("--out", default=None,
                    help="写入该文件（UTF-8）；不给则打到标准输出。"
                         "Windows 终端是 GBK 时务必用 --out，否则中文乱码")
    args = ap.parse_args()

    buf = io.StringIO()
    real_stdout = sys.stdout
    if args.out:
        sys.stdout = buf

    chs_path = CHS / args.relpath
    if not chs_path.exists():
        raise SystemExit("找不到 %s" % chs_path)
    eng = load(ENG / args.relpath, 0, 1)
    fr = load(FR / args.relpath, 0, 1)

    only = set(args.only_keys.split(",")) if args.only_keys else None

    rows = list(csv.reader(chs_path.open(encoding="utf-8-sig")))[1:]
    shown = 0
    seen_key = {}
    for idx, row in enumerate(rows, start=2):
        if len(row) < 3:
            continue
        key, src, trs = row[0], row[1], row[2]
        bkey = base_key(key)
        occurrence = seen_key.get(bkey, 0)
        seen_key[bkey] = occurrence + 1
        if only is not None and key not in only and bkey not in only:
            continue
        if not (args.start <= idx <= args.end):
            continue

        visible = TAG.sub("", trs)
        if args.suspicious:
            reasons = []
            ratio = len(visible.strip()) / max(1, len(TAG.sub("", src).strip()))
            if ratio < 0.30:
                reasons.append("短译%.2f" % ratio)
            if CJK.search(visible) and LATIN_RUN.search(visible):
                reasons.append("半中半英")
            if NUM.search(src) and not NUM.search(visible):
                reasons.append("丢数字")
            if NEG_EN.search(src) and not NEG_ZH.search(visible):
                reasons.append("丢否定")
            if not reasons:
                continue
            tag = "[" + ",".join(reasons) + "] "
        else:
            tag = ""

        print("── 行%d [%s] %s" % (idx, key, tag))
        print("  EN: %s" % src)
        print("  ZH: %s" % trs)
        values = fr.get(bkey)
        if not values:
            f = None
        else:
            f = values[occurrence] if occurrence < len(values) else values[-1]
        print("  FR: %s" % (f if f is not None else "（无）"))
        print()
        shown += 1
        if shown >= 200:
            print("…（达到 200 行上限，用 --from/--to 分段）")
            break

    print("共 %d 行" % shown)

    if args.out:
        sys.stdout = real_stdout
        Path(args.out).write_text(buf.getvalue(), encoding="utf-8")
        print("→ %s（%d 行）" % (args.out, shown))


if __name__ == "__main__":
    main()
