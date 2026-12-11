# -*- coding: utf-8 -*-
"""从 loc-int.umd 提取 .int，规范化为 Paratranz 三列 CSV。

产物与 Paratranz 导出的 `2026_10_29_20_00_20_97b211.zip` **逐字节一致**，
这是项目从 2026-10-29 起的 CSV 交换标准。

Paratranz CSV 格式（实测自该 zip，34 个文件全部遵守）
------------------------------------------------------
| 项 | 规格 |
| --- | --- |
| 目录 | 压缩包内 `utf8/` 前缀，保留相对路径（`utf8/Maps/_Alive_Single/M01_Bridge.csv`） |
| 列 | 3 列：`键值,原文,译文`，**无表头** |
| 编码 | UTF-8 **带 BOM** |
| 换行 | **LF**（不是 CRLF） |
| 引号 | 仅在必要时加（`csv.QUOTE_MINIMAL`） |
| 行序 | 与该文件 `.int` 里的键值行顺序一致 |

**重复键后缀规则**：同一文件内重复出现的键，每次出现都加 `#<n>`，其中 n =
该键在 `.int` 中**第几条键值行**（1-based）+ 1。等价于「把 `.int` 的键值行
前面加一行表头时，该行的行号」。实测 226/226 条全部吻合。

例：`Achievements.int` 的 `[Title]` 首条是第 1 条键值行 → `__PC__ACH1#2`。

**译文为空的行只输出 2 列**（`键值,原文`），不写空的第 3 列。实测 11 条
（`Equipments.csv` 的 `ENTER_TEXT_HERE` 占位符等）。

用法
----
    python script/int_to_paratranz.py                       # 用 package_out/CHS/update/loc-int.umd
    python script/int_to_paratranz.py --umd <loc-int.umd>
    python script/int_to_paratranz.py --intdir <已解包的 .int 目录> --outdir <CSV 输出目录>
    python script/int_to_paratranz.py --zip                   # 同时打成 Paratranz 风格的 zip
"""
import argparse
import csv
import io
import re
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'script'))


def read_int(path):
    """返回 [(键, 值)]，按 .int 中的出现顺序；跳过注释 / 段名 / 空行。"""
    raw = path.read_bytes().decode('utf-16-le')
    out = []
    for line in raw.split('\r\n'):
        t = line.strip()
        if not t or t.startswith(';') or '=' not in t:
            continue
        k, v = t.split('=', 1)
        out.append((k.strip(), v))
    return out


def to_paratranz(entries, eng_source):
    """[(键, 译文)] + {键: [英文原文...]} → Paratranz 三列行。

    格式规则（全部实测自样本 zip）：
    · 第 2 列**是英文原文**（ENG 基准），不是 .int 里的中文
    · 第 3 列是 .int 里的译文
    · **行序：唯一键按 .int 顺序排在前面，重复键按 .int 顺序排在后面**
      （Paratranz 把重复项推到末尾，三个含重复键的文件 100% 吻合）
    · 重复键加 `#<键值序号+1>`，n = 该键在 .int 中的第几条键值行（含重复）
    · 译文为空（或等于英文原文的占位符）只输出两列

    ENG 里没有该键时（如 3DM 的历史错键），第 2 列退回 .int 的值。
    """
    counts = Counter(k for k, _ in entries)

    # 先按 .int 顺序算好带后缀的键与英文原文
    numbered = []
    used = defaultdict(int)
    for idx, (key, value) in enumerate(entries, start=1):
        k = '%s#%d' % (key, idx + 1) if counts[key] > 1 else key
        srcs = eng_source.get(key)
        if srcs:
            src = srcs[used[key]] if used[key] < len(srcs) else srcs[-1]
        else:
            src = value                     # 兜底：ENG 无此键
        used[key] += 1
        numbered.append((k, src, key, value))

    # 行序：唯一键在前、重复键在后，各自保持 .int 顺序
    uniq = [r for r in numbered if counts[r[2]] == 1]
    dup = [r for r in numbered if counts[r[2]] > 1]
    rows = []
    for k, src, _key, value in uniq + dup:
        if is_untranslated(value, src):
            rows.append([k, src])
        else:
            rows.append([k, src, value])
    return rows


# 占位符：导出前若译文与英文原文相同且是这些标记，说明这条没有真正翻译
PLACEHOLDERS = {'ENTER_TEXT_HERE'}


def is_untranslated(value, source):
    """判断该行是否「没有译文」，决定输出两列还是三列。

    实测样本 zip 的规则：译文为空、或译文就是 `ENTER_TEXT_HERE` 这类占位符，
    就只写 `键,原文` 两列（Paratranz 侧显示为空待翻）。
    """
    v = (value or '').strip()
    if not v:
        return True
    if v in PLACEHOLDERS:
        return True
    return False


def load_eng_source(eng_root):
    """{相对路径(CVS): {键: [英文原文, ...]}} —— 第 2 列的权威来源。

    优先用**原版 `loc-int.umd` 解包出的 .int**（`package_out/ENG/loc-int_split/Localization`），
    它才是权威原文；ENG CSV 只是它的可读副本，且带 Excel 防注入引号
    （`'=`、`'- …`），拿它当原文会把引号带进 CHS 的原文列。

    传进来的是 .int 目录时走 .int 分支；否则退回读 CSV（兼容旧调用）。
    """
    out = {}
    root = Path(eng_root)
    ints = sorted(root.rglob('*.int'))
    if ints:
        for p in ints:
            rel = p.relative_to(root)
            acc = defaultdict(list)
            for k, v in read_int(p):
                acc[k].append(v)
            out[rel.with_suffix('.csv')] = acc
        return out

    for p in sorted(root.rglob('*.csv')):
        rel = p.relative_to(root)
        rows = list(csv.reader(p.open(encoding='utf-8-sig', newline='')))
        acc = defaultdict(list)
        for i, r in enumerate(rows):
            if not r or len(r) < 2:
                continue
            if i == 0 and r[0].strip().lstrip('﻿') in ('键值', 'Key', 'key'):
                continue
            acc[r[0].strip()].append(r[1])
        out[rel] = acc
    return out


def guard_excel(value):
    """以 `= + - @` 开头时加单引号，避免 Excel/Paratranz 当公式解析。

    样本 zip 就是这么写的（`'=`、`'- 找 2 块电池…`），而 `.int` 里是裸值，
    所以导回 Paratranz 时必须重新加。回填时由 `apply_by_key.unguard_excel`
    还原 —— 两者是一对。
    """
    if value and value[0] in '=+-@':
        return "'" + value
    return value


def write_paratranz_csv(rows, path):
    """按 Paratranz 规格写出：UTF-8 BOM + LF + QUOTE_MINIMAL + Excel 防注入。"""
    guarded = []
    for row in rows:
        guarded.append([row[0]] + [guard_excel(c) for c in row[1:]])
    buf = io.StringIO(newline='')
    writer = csv.writer(buf, lineterminator='\n', quoting=csv.QUOTE_MINIMAL)
    writer.writerows(guarded)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'\xef\xbb\xbf' + buf.getvalue().encode('utf-8'))


def load_entries_from_umd(umd):
    """从 loc-int.umd 读出 {相对 CSV 路径: [(键, 值)]}。"""
    from pack_epck import unpack
    from rebuild_loc import split_payload

    payload = unpack(Path(umd).read_bytes())[3]
    blobs, _gap, _tail = split_payload(payload)
    out = {}
    for name, blob in blobs:
        rel = Path(name.replace(chr(92), '/'))
        if rel.parts and rel.parts[0] == 'Localization':
            rel = Path(*rel.parts[1:])
        lines = blob.decode('utf-16-le').split('\r\n')
        entries = []
        for line in lines:
            t = line.strip()
            if not t or t.startswith(';') or '=' not in t:
                continue
            k, v = t.split('=', 1)
            entries.append((k.strip(), v))
        out[rel.with_suffix('.csv')] = entries
    return out


def load_entries_from_dir(intdir):
    out = {}
    root = Path(intdir)
    for p in sorted(root.rglob('*.int')):
        out[p.relative_to(root).with_suffix('.csv')] = read_int(p)
    return out


def main():
    ap = argparse.ArgumentParser(
        description='从 loc-int.umd 提取 .int 并规范化为 Paratranz 三列 CSV')
    ap.add_argument('--umd', default=str(ROOT / 'package_out/CHS/update/loc-int.umd'),
                    help='源 loc-int.umd')
    ap.add_argument('--intdir', default=None,
                    help='改用已解包的 .int 目录（优先于 --umd）')
    ap.add_argument('--outdir', default=str(ROOT / 'localization/csv/CHS/Localization'),
                    help='CSV 输出根目录')
    ap.add_argument('--zip', action='store_true',
                    help='同时打成 utf8/ 前缀的 Paratranz 风格 zip')
    ap.add_argument('--zip-out', default=None, help='zip 输出路径')
    ap.add_argument('--name', default=None,
                    help='zip 文件名前缀，默认按 Paratranz 时间戳格式')
    ap.add_argument('--eng', default=str(ROOT / 'localization/csv/ENG/Localization'),
                    help='英文基准目录（第 2 列取这里的原文）')
    ap.add_argument('--quiet', action='store_true')
    args = ap.parse_args()

    if args.intdir:
        data = load_entries_from_dir(args.intdir)
        src = args.intdir
    else:
        data = load_entries_from_umd(args.umd)
        src = args.umd

    eng = load_eng_source(args.eng)
    missing_eng = []

    outdir = Path(args.outdir)
    written = []
    total = empty = 0
    for rel, entries in sorted(data.items(), key=lambda x: str(x[0])):
        rows = to_paratranz(entries, eng.get(rel, {}))
        path = outdir / rel
        write_paratranz_csv(rows, path)
        n_empty = sum(1 for r in rows if len(r) == 2)
        written.append((rel, len(rows), n_empty))
        total += len(rows)
        empty += n_empty
        if rel not in eng:
            missing_eng.append(str(rel))
        if not args.quiet:
            print('  %-46s %4d 行%s' % (rel.as_posix(), len(rows),
                                        '（%d 行无译文）' % n_empty if n_empty else ''))

    if missing_eng:
        print('!! 英文基准里缺这些文件: %s' % missing_eng)

    print('\n源: %s' % src)
    print('写出 %d 个 CSV 到 %s' % (len(written), outdir))
    print('合计 %d 行，其中无译文的 %d 行（输出为两列）' % (total, empty))

    if args.zip:
        if args.zip_out:
            zpath = Path(args.zip_out)
        else:
            from datetime import datetime
            name = args.name or datetime.now().strftime('%Y_%m_%d_%H_%M_%S')
            zpath = outdir.parent / ('%s_paratranz.zip' % name)
        zpath.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_DEFLATED) as zf:
            for rel, _n, _e in written:
                zf.write(outdir / rel, 'utf8/' + rel.as_posix())
        print('打包 → %s（%d 项）' % (zpath, len(written)))


if __name__ == '__main__':
    main()
