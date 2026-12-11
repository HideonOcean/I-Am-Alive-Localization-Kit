# -*- coding: utf-8 -*-
"""
localization/csv → localization/txt 文本导出

用途：把 <lang>/Localization/**/*.csv 里「键值 / 原文 / 译文」导出成便于阅读与
diff 的纯文本，输出到 localization/txt/<lang>/Localization/**/*.txt。

格式（每个 CSV 对应一个 TXT）：
    ; <语言> - <相对路径>
    ; 条目 <n>，已译 <m>，未译 <k>

    [<段落>]
    <键>=<译文>            ← 有译文时
    <键>=<原文>            ← 无译文时（原文列）

用法：
    python script/export_txt.py                 # 全部语言
    python script/export_txt.py CHS             # 只导 CHS
    python script/export_txt.py CHS ENG FR      # 指定多个
"""
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSV_ROOT = ROOT / 'localization' / 'csv'
TXT_ROOT = ROOT / 'localization' / 'txt'
LANGS = ('ENG', 'CHS', 'FR')
# 只导基线目录。`review_rounds/` 里是逐轮变动表、`backup/csv_chs_*` 是历史备份，
# 它们与基线同构，rglob 会把同一批条目算成两三遍，直接污染字库码点统计。
BASELINE_DIR = 'Localization'


HEADER_KEYS = ('键值', 'Key', 'key')


def read_rows(path):
    """读 CSV，返回 [{键值, 原文, 译文}]。

    CHS 自 2026-10-29 起是 Paratranz 三列导出（无表头）。旧版用 `csv.DictReader`，
    无表头时会把**第一条数据当作表头**，结果每份文件少一行、字段名全错——
    导出的 txt 因此不含最新译文。这里先判表头再决定按列名还是按列序取。
    """
    with open(path, encoding='utf-8-sig', newline='') as f:
        rows = list(csv.reader(f))
    if not rows:
        return []
    first = rows[0]
    has_header = bool(first) and first[0].strip().lstrip('﻿') in HEADER_KEYS
    if has_header:
        names = [c.strip() for c in first]
        def col(name, fallback):
            return names.index(name) if name in names else fallback
        ci, si, ti = col('键值', 0), col('原文', 1), col('译文', 2)
        body = rows[1:]
    else:
        ci, si, ti = 0, 1, 2
        body = rows

    out = []
    for r in body:
        if not r:
            continue
        out.append({
            '键值': r[ci] if len(r) > ci else '',
            '原文': r[si] if len(r) > si else '',
            '译文': r[ti] if len(r) > ti else '',
        })
    return out


def section_of(key):
    """从键名推断段落名（与 .int 的 [Section] 对齐：取前缀到第一个下划线组）。

    实际 .int 的段落划分来自原文件；CSV 只存键值，所以这里用文件名做段落，
    保持输出稳定可 diff。
    """
    return None


def export_one(src, dst, lang):
    rows = read_rows(src)
    rel = src.relative_to(CSV_ROOT / lang)
    lines = []
    head = '; %s - %s' % (lang, rel.as_posix())
    translated = sum(1 for r in rows if (r.get('译文') or '').strip())
    lines.append(head)
    lines.append('; 条目 %d，已译 %d，未译 %d' % (
        len(rows), translated, len(rows) - translated))
    lines.append('')
    for r in rows:
        key = (r.get('键值') or '').strip()
        src_text = (r.get('原文') or '').strip()
        tr = (r.get('译文') or '').strip()
        if not key:
            continue
        value = tr if tr else src_text
        # 换行在 INI 值里不合法，压成空格
        value = value.replace('\r\n', ' ').replace('\n', ' ').replace('\r', ' ')
        lines.append('%s=%s' % (key, value))
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return len(rows), translated


def main():
    langs = [a.upper() for a in sys.argv[1:]] or LANGS
    for lang in langs:
        src_root = CSV_ROOT / lang
        if not src_root.exists():
            print('跳过 %s（无目录）' % lang)
            continue
        files = sorted((src_root / BASELINE_DIR).rglob('*.csv'))
        total = tr = 0
        for src in files:
            rel = src.relative_to(src_root).with_suffix('.txt')
            dst = TXT_ROOT / lang / rel
            n, t = export_one(src, dst, lang)
            total += n
            tr += t
        print('%-4s %2d 个文件 → %s（条目 %d，已译 %d，未译 %d）'
              % (lang, len(files), TXT_ROOT / lang, total, tr, total - tr))


if __name__ == '__main__':
    main()
