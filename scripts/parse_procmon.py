# -*- coding: utf-8 -*-
"""解析 Process Monitor 导出的 CSV，抽出游戏实际读过的字体/本地化文件。

为什么需要它：ProcMon 抓一次动辄几十万行，肉眼在 GUI 里翻不现实；
而这个脚本只保留「路径像资源文件」的行，并把两类结果分开看：

  · SUCCESS        —— 真的打开了这个文件
  · NAME NOT FOUND —— 游戏**试探过**这个路径但文件不存在

第二类才是关键：游戏在 UI.umd 之外还会去找松散文件（社区结论），
那些「找不到」的路径就是它支持的投放位置。

用法：
    python script/parse_procmon.py <procmon.csv>
    python script/parse_procmon.py <procmon.csv> --process IAmAlive_game.exe
    python script/parse_procmon.py <procmon.csv> --ext ffd,utx,umd,int,dds
    python script/parse_procmon.py <procmon.csv> --out temp/procmon_report.md

CSV 用 ProcMon 的 File → Save → Format: CSV 导出。
编码自动识别（UTF-8 BOM / UTF-16 / GBK）。
"""
import argparse
import csv
import io
import os
import sys
from collections import Counter, defaultdict


DEFAULT_EXTS = ('ffd', 'utx', 'umd', 'int', 'dds', 'fnt', 'ttf', 'ini')
FONT_HINT = ('font', 'loc', 'localization', 'ui\\', 'ui/', 'texture')


def read_text(path):
    raw = open(path, 'rb').read()
    if raw[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return raw.decode('utf-16')
    if raw[:3] == b'\xef\xbb\xbf':
        return raw[3:].decode('utf-8', 'replace')
    for enc in ('utf-8', 'gbk', 'latin-1'):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode('latin-1')


def pick(cols, *names):
    """按名字取列（大小写与空格不敏感），取不到返回 None。"""
    low = {c.strip().lower(): c for c in cols}
    for n in names:
        if n.lower() in low:
            return low[n.lower()]
    return None


def norm(path):
    return (path or '').replace('/', '\\')


def main():
    ap = argparse.ArgumentParser(description='解析 ProcMon CSV，抽出资源文件访问')
    ap.add_argument('csv')
    ap.add_argument('--process', default='IAmAlive',
                    help='进程名过滤（子串、大小写不敏感）；给 "-" 表示不过滤')
    ap.add_argument('--ext', default=','.join(DEFAULT_EXTS),
                    help='只保留这些扩展名的路径')
    ap.add_argument('--out', default=None, help='输出 Markdown 报告到该文件')
    args = ap.parse_args()

    exts = tuple(e.strip().lstrip('.').lower()
                 for e in args.ext.split(',') if e.strip())
    text = read_text(args.csv)
    rdr = csv.reader(io.StringIO(text))
    try:
        cols = next(rdr)
    except StopIteration:
        raise SystemExit('CSV 是空的')

    c_proc = pick(cols, 'Process Name', 'Process')
    c_op = pick(cols, 'Operation')
    c_path = pick(cols, 'Path')
    c_res = pick(cols, 'Result')
    c_time = pick(cols, 'Time of Day', 'Time')
    if not (c_path and c_res):
        raise SystemExit('CSV 里找不到 Path / Result 列，确认导出的是 ProcMon CSV。\n'
                         '实际列：%s' % cols)
    idx = {k: cols.index(v) for k, v in
           (('proc', c_proc), ('op', c_op), ('path', c_path),
            ('res', c_res), ('time', c_time)) if v}

    total = 0
    matched = 0
    ok = defaultdict(Counter)          # path -> {result: n}
    probes = defaultdict(set)          # 不存在的路径 -> 进程
    ops = Counter()
    proc_seen = Counter()

    for row in rdr:
        total += 1
        if len(row) <= idx['path'] or len(row) <= idx['res']:
            continue
        proc = row[idx['proc']] if 'proc' in idx else ''
        path = norm(row[idx['path']])
        res = (row[idx['res']] or '').strip()
        op = row[idx['op']] if 'op' in idx else ''

        if args.process != '-' and args.process.lower() not in proc.lower():
            continue
        low = path.lower()
        if not any(low.endswith('.' + e) for e in exts):
            continue

        matched += 1
        proc_seen[proc] += 1
        ops[op] += 1
        ok[path][res] += 1
        if 'NOT FOUND' in res.upper():
            probes[path].add(proc)

    lines = []
    w = lines.append
    w('# Process Monitor 解析报告')
    w('')
    w('- 来源：`%s`' % os.path.basename(args.csv))
    w('- CSV 总行数 **%d**，命中资源扩展名 **%d** 行' % (total, matched))
    w('- 进程过滤：%s' % ('（不过滤）' if args.process == '-' else '`%s*`' % args.process))
    w('- 扩展名：%s' % ', '.join('.' + e for e in exts))
    w('')

    if not matched:
        w('## ⚠ 没有命中')
        w('')
        w('可能原因：进程名不对（用 `--process IAmAlive` 或 `-` 放开）、')
        w('抓包时游戏没启动、或过滤器把事件挡掉了。')
        emit(lines, args.out)
        return

    w('## 进程')
    w('')
    for p, n in proc_seen.most_common():
        w('- `%s` %d 行' % (p, n))
    w('')

    w('## 操作类型')
    w('')
    for o, n in ops.most_common(12):
        w('- `%s` %d' % (o, n))
    w('')

    # 打开了哪些
    opened = {p: c for p, c in ok.items()
              if any('SUCCESS' in r.upper() for r in c)}
    w('## ✅ 实际打开成功的资源文件（%d 个）' % len(opened))
    w('')
    if not opened:
        w('（无。说明游戏没有单独打开任何 .ffd/.utx/.int，全部从容器里读）')
    else:
        w('| 路径 | 次数 |')
        w('| --- | ---: |')
        for p, c in sorted(opened.items(), key=lambda kv: -sum(kv[1].values()))[:60]:
            w('| `%s` | %d |' % (p, sum(c.values())))
    w('')

    w('## 🔍 试探过但不存在的路径（%d 个）' % len(probes))
    w('')
    w('> 这些是游戏**去找了但没找到**的位置。它暴露了游戏的搜索顺序——')
    w('> 把文件放到这些路径上，游戏就会读到。')
    w('')
    if not probes:
        w('（无。游戏没有尝试过任何缺失的资源路径。）')
    else:
        fonty = [p for p in probes
                 if any(h in p.lower() for h in FONT_HINT)]
        w('### 与字体/本地化相关的（%d 个）' % len(fonty))
        w('')
        for p in sorted(fonty)[:60]:
            w('- `%s`' % p)
        w('')
        rest = sorted(p for p in probes if p not in set(fonty))
        if rest:
            w('<details><summary>其它 %d 个</summary>' % len(rest))
            w('')
            for p in rest[:120]:
                w('- `%s`' % p)
            w('')
            w('</details>')
            w('')

    emit(lines, args.out)


def emit(lines, out):
    body = '\n'.join(lines) + '\n'
    if out:
        with io.open(out, 'w', encoding='utf-8') as f:
            f.write(body)
        print(body)
        print('→ 已写入 %s' % out)
    else:
        sys.stdout.write(body)


if __name__ == '__main__':
    main()
