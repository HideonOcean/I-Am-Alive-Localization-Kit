# -*- coding: utf-8 -*-
"""给「同一文件内重复的键值」加上 `#<行号>` 后缀，让每行键值唯一。

为什么需要它
------------
`.int` 里同名键会跨 section 重复（`Achievements.int` 的 `[Title]` /
`[Description]` / `[Popup]` 三段都有 `__PC__ACH1..14`；`Equipments.int` 每个
物品段落都有 `Name` / `Description` / `Pickedup`）。CSV 侧同样如此，全库
4 个文件、232 行受影响：

    Achievements.csv   42 行（14 个键 × 3 段）
    Controls.csv        6 行（3 个键）
    Equipments.csv    107 行（Name/Description/Pickedup/PickedupRefill）
    Menus.csv          77 行（38 个键）

按键名建 dict 会把同名的几行写成同一个值 → 内容整体错位。加行号后缀后键值
唯一，按键回填/比对不再歧义。

规则
----
- **只改重复键**：同一文件内出现 ≥2 次的键，**每次出现**都加后缀（含第 1 次），
  避免同键两种形态。
- **后缀 = 该行在 CSV 里的行号**：表头为第 1 行，首条数据为第 2 行，与
  一校/二校变动表的 `行号` 列同一口径。
- **不重复的键原样不动**；键值、原文、译文、上下文以外的列一概不碰。
- CSV 无单元格内换行（已实测 34 文件 3,977 行全为一行一记录），因此记录序号
  加 1 即物理行号，加后缀不会改变行数。

保真
----
逐文件保留原编码（BOM 有无）、换行（CRLF）、引号风格（整表 QUOTE_ALL 的
文件仍整表加引号），改完再做一次「除键值列外逐字节相同」的自检。

用法
----
    python script/normalize_keys.py --check                  # 只统计，不写文件
    python script/normalize_keys.py --dry-run                # 打印将要改的键
    python script/normalize_keys.py                          # 实际写入（先自动备份）
    python script/normalize_keys.py --file Menus.csv         # 只处理单个文件
"""
import argparse
import csv
import io
import json
import shutil
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BASE = ROOT / "localization/csv/CHS/Localization"
BACKUP_ROOT = ROOT / "backup"
BOM = b"\xef\xbb\xbf"


def load_csv(path):
    """返回 (rows, meta)。meta 记录 BOM / 换行 / 引号风格，供原样写回。"""
    raw = path.read_bytes()
    has_bom = raw.startswith(BOM)
    text = raw[3:].decode("utf-8") if has_bom else raw.decode("utf-8")
    if "\r\n" not in text:
        raise SystemExit("%s: 预期 CRLF 换行" % path)
    rows = list(csv.reader(io.StringIO(text, newline="")))
    first_data = next((r for r in rows[1:] if r), None)
    meta = {
        "has_bom": has_bom,
        "newline": "\r\n",
        # 整表加引号的文件（Barks/Menus/Tutorials 等）写回时仍整表加引号
        "quote_all": bool(first_data and text.split("\r\n")[1].startswith('"')),
        "raw": raw,
    }
    return rows, meta


def dump_csv(rows, meta):
    buf = io.StringIO(newline="")
    writer = csv.writer(
        buf,
        lineterminator=meta["newline"],
        quoting=csv.QUOTE_ALL if meta["quote_all"] else csv.QUOTE_MINIMAL,
    )
    writer.writerows(rows)
    data = buf.getvalue().encode("utf-8")
    return (BOM + data) if meta["has_bom"] else data


def plan_file(path, rel):
    """算出该文件要改的 (行号, 原键, 新键)；不改动任何内容。"""
    rows, meta = load_csv(path)
    header, body = rows[0], rows[1:]
    counts = Counter(r[0] for r in body if r and r[0])
    changes = []
    for offset, row in enumerate(body):
        lineno = offset + 2                      # 表头是第 1 行
        if not row or not row[0]:
            continue
        key = row[0]
        if counts[key] > 1:
            changes.append((lineno, key, "%s#%d" % (key, lineno)))
    return rows, meta, changes


def apply_changes(rows, changes):
    by_line = {line: new for line, _old, new in changes}
    for offset, row in enumerate(rows[1:]):
        lineno = offset + 2
        if lineno in by_line:
            row[0] = by_line[lineno]


def verify(old_rows, new_rows, changes):
    """键值列之外必须逐字节相同；键值列只允许被计划内的行变化。"""
    planned = {(line, new) for line, _old, new in changes}
    problems = []
    if len(old_rows) != len(new_rows):
        problems.append("行数变了 %d → %d" % (len(old_rows), len(new_rows)))
    for i, (a, b) in enumerate(zip(old_rows, new_rows)):
        lineno = i + 1
        if len(a) != len(b):
            problems.append("第 %d 行列数变了" % lineno)
            continue
        for col in range(1, len(a)):
            if a[col] != b[col]:
                problems.append("第 %d 行第 %d 列被改动" % (lineno, col + 1))
        if a[0] != b[0] and (lineno, b[0]) not in planned:
            problems.append("第 %d 行键值出现计划外改动" % lineno)
    keys = [r[0] for r in new_rows[1:] if r and r[0]]
    dup = [k for k, n in Counter(keys).items() if n > 1]
    if dup:
        problems.append("仍有重复键：%s" % dup[:5])
    return problems


def check_keys(path):
    rows, _ = load_csv(path)
    keys = [r[0] for r in rows[1:] if r and r[0]]
    return {k: n for k, n in Counter(keys).items() if n > 1}


def main():
    ap = argparse.ArgumentParser(description="重复键加 #行号 后缀")
    ap.add_argument("--base", default=str(DEFAULT_BASE), help="CSV 根目录")
    ap.add_argument("--file", default=None, help="只处理该相对路径")
    ap.add_argument("--check", action="store_true", help="只报告重复键，不写文件")
    ap.add_argument("--dry-run", action="store_true", help="列出改动，不写文件")
    ap.add_argument("--report", default=None, help="把改动明细写成 JSON")
    args = ap.parse_args()

    base = Path(args.base)
    if not base.is_dir():
        raise SystemExit("找不到 CSV 目录: %s" % base)

    targets = sorted(base.rglob("*.csv"))
    if args.file:
        targets = [base / args.file]

    if args.check:
        total = 0
        for path in targets:
            dup = check_keys(path)
            if dup:
                n = sum(dup.values())
                total += n
                print("%-40s 重复键 %3d 个 / 涉及 %3d 行"
                      % (path.relative_to(base), len(dup), n))
        print("合计 %d 行需要加后缀" % total)
        return

    all_changes = []
    payload = []
    for path in targets:
        rel = path.relative_to(base).as_posix()
        rows, meta, changes = plan_file(path, rel)
        if not changes:
            continue
        all_changes.append((path, rel, rows, meta, changes))
        for line, old, new in changes:
            payload.append({"file": rel, "line": line, "old": old, "new": new})

    if not payload:
        print("没有重复键，无需处理")
        return

    if args.dry_run:
        for path, rel, _rows, _meta, changes in all_changes:
            print("--- %s（%d 行）" % (rel, len(changes)))
            for line, old, new in changes[:6]:
                print("    第 %-4d 行  %s  →  %s" % (line, old, new))
            if len(changes) > 6:
                print("    … 共 %d 行" % len(changes))
        print("合计 %d 文件 / %d 行（未写文件）" % (len(all_changes), len(payload)))
        return

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = BACKUP_ROOT / ("csv_chs_pre_keynorm_%s" % stamp)
    written = 0
    for path, rel, rows, meta, changes in all_changes:
        original = load_csv(path)[0]
        apply_changes(rows, changes)
        new_raw = dump_csv(rows, meta)
        problems = verify(original, rows, changes)

        # 回读自检：写盘后再解析一次，确认与内存结果一致
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_bytes(new_raw)
        reread, _ = load_csv(tmp)
        problems += verify(original, reread, changes)
        if problems:
            tmp.unlink()
            raise SystemExit("%s 自检失败：\n  - %s" % (rel, "\n  - ".join(problems)))

        dst = backup / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, dst)
        tmp.replace(path)
        written += 1
        print("✔ %-40s %3d 行  → 备份 %s" % (rel, len(changes), dst.relative_to(ROOT)))

    if args.report:
        rp = Path(args.report)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(payload, ensure_ascii=False, indent=1),
                      encoding="utf-8")
        print("改动明细 → %s" % rp)

    print("完成：%d 文件 / %d 行；备份目录 %s" % (written, len(payload), backup))

    # 收尾：全库复查，必须零重复
    left = {p.relative_to(base).as_posix(): check_keys(p) for p in targets}
    left = {k: v for k, v in left.items() if v}
    print("复查：%s" % ("仍有重复键 %s" % left if left else "34 文件键值全部唯一"))


if __name__ == "__main__":
    sys.exit(main())
