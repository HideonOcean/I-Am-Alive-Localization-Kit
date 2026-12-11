# -*- coding: utf-8 -*-
"""按「键名 + 出现次序」把 CHS CSV 译文写回 .int 骨架 —— 行序无关的回填。

为什么不再按位置
----------------
旧链路（`apply_csv_to_int.py`）依赖「CSV 与 .int 的键值行顺序完全一致」。
2026-10-29 起 CHS CSV 被换成 Paratranz 三列导出（无表头、无上下文列），
行序与 ENG/.int 权威顺序**已错开**（Menus 按位置对齐 0/417、Equipments 38/108）。
继续按位置回填会把译文写到错误的键上（整表串行）。

匹配规则
--------
1. **键名 + 出现次序**：唯一键直接匹配；重复键用「该键在 CSV 中第 n 次出现」
   对应「该键在 .int 中第 n 次出现」。`#行号` 后缀只在 CSV 内部消歧，
   回填前剥掉，**不参与匹配**。
2. **键名对不上时按原文匹配**：CSV 的键若是历史遗留的错误键名
   （如 3DM 的 `VO_MAP_IAA_M04_013_03SAM_DRY` 实为 `VO_MAP_IAA_S01_010_03SAM_DRY`），
   则在本文件的 .int 里找「英文原文相同、且尚无 CSV 行认领」的键。
   恰好唯一命中才采用，否则告警跳过。
3. **译文为空则不动骨架**：Paratranz 导出里没有译文列的行（占位符
   `ENTER_TEXT_HERE`、按钮图标 `<img src=...>` 等）保留骨架原值。
   这与「未翻译时游戏显示英文」一致，也避免把已发布的文本清空。

用法
----
    python script/apply_by_key.py <csv目录> <输出目录> --template <ENG .int 目录>
    python script/apply_by_key.py ... --dry-run        # 只报告，不写文件

写盘后自动自检：键值行逐行等于「骨架键 + CSV 译文（或骨架原值）」，
非键值行（注释 / 段名 / 空行）逐字节保留。
"""
import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

KEY_SUFFIX = re.compile(r'#\d+$')
HEADER_KEYS = ('键值', 'Key', 'key', '﻿键值')


def base_key(key):
    """`Name#17` → `Name`。后缀只用于 CSV 内部消歧，不参与匹配。"""
    return KEY_SUFFIX.sub('', (key or '').strip()).lstrip('﻿')


def unguard_excel(value):
    """还原为 Excel 公式注入加的单引号保护（`'=X` → `=X`，`'-` 同理）。

    只有「'=」「'+」「'-」「'@」这种双字符前缀才还原；
    `'Cause`、`'em` 等真实撇号开头的文本保持不变。
    """
    if len(value) > 1 and value[0] == "'" and value[1] in '=+-@':
        return value[1:]
    return value


def read_int(path):
    """返回 (原始行列表, [(行下标, 键, 值)]) —— 保留 BOM 与全部非键值行。"""
    raw = path.read_bytes().decode('utf-16-le')
    lines = raw.split('\r\n')
    kvs = []
    for i, line in enumerate(lines):
        t = line.strip()
        if not t or t.startswith(';') or '=' not in t:
            continue
        k, v = t.split('=', 1)
        kvs.append((i, k.strip(), v))
    return lines, kvs


def read_csv(path):
    """返回 [(键, 原文, 译文)]，跳过表头行（若存在）与空键。"""
    rows = list(csv.reader(path.open(encoding='utf-8-sig', newline='')))
    out = []
    for i, r in enumerate(rows):
        if not r or not r[0].strip():
            continue
        if i == 0 and r[0].strip() in HEADER_KEYS:
            continue                      # 兼容仍带表头的文件
        key = base_key(r[0])
        source = r[1] if len(r) > 1 else ''
        trans = unguard_excel(r[2]) if len(r) > 2 else ''
        out.append((key, source, trans))
    return out


def build_mapping(rows, kvs, name):
    """CSV 行 → .int 键值行下标。返回 (映射, 未命中的键, 告警)。"""
    int_by_key = defaultdict(list)        # 键 → [行下标...]，保持 .int 顺序
    for lineno, intkey, _ in kvs:
        int_by_key[intkey].append(lineno)
    int_source = {lineno: val for lineno, _, val in kvs}

    csv_by_key = defaultdict(list)        # 键 → [(下标 in rows)...]
    for idx, (key, _src, _tr) in enumerate(rows):
        csv_by_key[key].append(idx)

    mapping = {}                          # rows 下标 → .int 行下标
    claimed = set()                       # 已被认领的 .int 行
    unmatched = []
    warnings = []

    # ① 键名 + 出现次序
    # 出现次数不等时不能按次序硬配：Paratranz 会按 key 去重，留下「原文取自 A 次、
    # 译文取自 B 次」的混合行（实测 Controls.csv 的 __PC__ACTION_E_RB 就是如此，
    # 硬配会把按钮图标写成字母 E）。这类键整体放弃，保留骨架原值并告警。
    for idx, (key, _src, _tr) in enumerate(rows):
        slots = int_by_key.get(key)
        if not slots:
            unmatched.append(idx)
            continue
        if len(slots) != len(csv_by_key[key]):
            warnings.append('%s: 键 %s 在 .int 中出现 %d 次、CSV 只有 %d 行，'
                            '次数不等，该键保留骨架原值（需人工补行）'
                            % (name, key, len(slots), len(csv_by_key[key])))
            continue
        pos = csv_by_key[key].index(idx)
        mapping[idx] = slots[pos]
        claimed.add(slots[pos])

    # ② 键名对不上 → 按原文匹配未被认领的键
    fixed = []
    for idx in list(unmatched):
        key, src, _tr = rows[idx]
        cands = [ln for ln, ik, iv in kvs
                 if ln not in claimed and iv == src and ik not in csv_by_key]
        if len(cands) == 1:
            mapping[idx] = cands[0]
            claimed.add(cands[0])
            fixed.append((key, next(k for ln, k, _ in kvs if ln == cands[0])))
            unmatched.remove(idx)
        elif len(cands) > 1:
            warnings.append('%s: 键 %s 按原文匹配到 %d 个候选，无法确定'
                            % (name, key, len(cands)))
    return mapping, unmatched, warnings, fixed


def process(csv_path, out_path, template_path, dry_run=False, stats=None):
    lines, kvs = read_int(template_path)
    rows = read_csv(csv_path)

    mapping, unmatched, warnings, fixed = build_mapping(rows, kvs, csv_path.name)

    # .int 侧有、CSV 没给的行 → 保留骨架值（未翻译的占位符属正常）
    uncovered = [k for ln, k, _ in kvs if ln not in mapping.values()]

    filled = empty = changed = 0
    for idx, lineno in mapping.items():
        _key, _src, trans = rows[idx]
        if not trans.strip():
            empty += 1
            continue                      # 译文为空 → 保留骨架原值
        head, old = lines[lineno].split('=', 1)
        if trans != old:
            changed += 1
        lines[lineno] = head + '=' + trans
        filled += 1

    if not dry_run:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes('\r\n'.join(lines).encode('utf-16-le'))

    stats['rows'] = len(rows)
    stats['filled'] = filled
    stats['changed'] = changed
    stats['empty'] = empty
    stats['uncovered'] = uncovered
    stats['unmatched'] = [rows[i][0] for i in unmatched]
    stats['warnings'] = warnings
    stats['fixed'] = fixed
    return lines, kvs


def verify(csv_path, out_path, template_path):
    """回读自检：键序列不变；每个被写入的行值等于 CSV 译文；其余行逐字节不变。"""
    tpl_lines, tpl_kvs = read_int(template_path)
    out_lines, out_kvs = read_int(out_path)
    rows = read_csv(csv_path)

    problems = []
    if [k for _, k, _ in tpl_kvs] != [k for _, k, _ in out_kvs]:
        problems.append('键序列与骨架不一致')
    if len(tpl_lines) != len(out_lines):
        problems.append('行数与骨架不一致')

    mapping, _, _, _ = build_mapping(rows, tpl_kvs, csv_path.name)
    written = {lineno: rows[idx][2] for idx, lineno in mapping.items()
               if rows[idx][2].strip()}

    for i, (a, b) in enumerate(zip(tpl_lines, out_lines)):
        if i in written:
            got = b.split('=', 1)[1] if '=' in b else None
            if got != written[i]:
                problems.append('第 %d 行值不符：期望 %r 实际 %r'
                                % (i + 1, written[i], got))
                break
            if a.split('=', 1)[0] != b.split('=', 1)[0]:
                problems.append('第 %d 行键名被改动' % (i + 1))
                break
        elif a != b:
            problems.append('第 %d 行非目标行被改动' % (i + 1))
            break
    return problems


def main():
    ap = argparse.ArgumentParser(description='按键名 + 出现次序回填 .int')
    ap.add_argument('csvdir', help='CSV 根目录')
    ap.add_argument('outdir', help='输出 .int 根目录')
    ap.add_argument('--template', required=True, help='.int 骨架目录')
    ap.add_argument('--dry-run', action='store_true', help='只报告，不写文件')
    ap.add_argument('--quiet', action='store_true')
    args = ap.parse_args()

    csv_root = Path(args.csvdir)
    out_root = Path(args.outdir)
    tpl_root = Path(args.template)
    for p in (csv_root, tpl_root):
        if not p.exists():
            raise SystemExit('找不到目录: %s' % p)

    files = sorted(csv_root.rglob('*.csv'))
    if not files:
        raise SystemExit('CSV 目录里没有 .csv: %s' % csv_root)

    total = filled_all = empty_all = 0
    all_uncovered = []
    all_unmatched = []
    all_warn = []
    all_fixed = []

    for cp in files:
        rel = cp.relative_to(csv_root).with_suffix('.int')
        out_path = out_root / rel
        tpl_path = tpl_root / rel

        _lines, kvs = read_int(tpl_path)
        stats = {}
        process(cp, out_path, tpl_path, dry_run=args.dry_run, stats=stats)
        total += stats['rows']
        filled_all += stats['filled']
        empty_all += stats['empty']
        all_uncovered += [(rel.as_posix(), k) for k in stats['uncovered']]
        all_unmatched += [(rel.as_posix(), k) for k in stats['unmatched']]
        all_warn += stats['warnings']
        all_fixed += [(rel.as_posix(),) + f for f in stats['fixed']]

        if not args.dry_run:
            problems = verify(cp, out_path, tpl_path)
            if problems:
                raise SystemExit('%s 自检失败：\n  - %s'
                                 % (rel, '\n  - '.join(problems[:5])))
        if not args.quiet:
            print('  %-46s CSV %4d 行  写入 %4d（改动 %4d） 空译文 %3d'
                  % (rel.as_posix(), stats['rows'], stats['filled'],
                     stats['changed'], stats['empty']))

    print()
    print('CSV 行数 %d | 写入译文 %d 条 | 空译文（保留骨架）%d 条'
          % (total, filled_all, empty_all))
    print('.int 中无对应 CSV 行的键：%d 个（保留骨架值）' % len(all_uncovered))
    for rel, k in all_uncovered[:10]:
        print('    %-42s %s' % (rel, k))
    if all_fixed:
        print('按原文校正的键名 %d 处：' % len(all_fixed))
        for rel, old, new in all_fixed:
            print('    %-42s %s → %s' % (rel, old, new))
    if all_unmatched:
        print('!! 未匹配的 CSV 行 %d 条：' % len(all_unmatched))
        for rel, k in all_unmatched[:10]:
            print('    %-42s %s' % (rel, k))
    for w in all_warn[:10]:
        print('!! ' + w)
    if not args.dry_run:
        print('输出目录: %s' % out_root)


if __name__ == '__main__':
    main()
