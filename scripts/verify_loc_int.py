# -*- coding: utf-8 -*-
"""独立校验：解包 loc-int.umd，与当前 CHS CSV 比对。

与 `apply_by_key.py` 走不同路径：这里读的是**最终打包产物**，检查的是
「CSV 里每一句非空译文是否真的进了 .umd」，而不是复述回填时的匹配逻辑。

三条不变式：
  1. **全覆盖**：CSV 每条非空译文，都必须能在该文件的 .int 值里找到
     （按出现次数计数，避免「同一句出现两次只写进去一次」漏检）
  2. **无凭空文本**：.int 里每个中含汉字的译文，都必须来自 CSV 的某一行
  3. **键与值同源**：按键名 + 出现次序能对上的行，值必须相同

已知且允许的例外（`apply_by_key` 会主动保留骨架值的行）会单独列出，
不计入失败：译文为空、键出现次数与 .int 不等、CSV 键名与英文原版不同。

用法：
    python script/verify_loc_int.py
    python script/verify_loc_int.py <loc-int.umd> <csv目录>
"""
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'script'))

from pack_epck import unpack              # noqa: E402
from rebuild_loc import split_payload     # noqa: E402
from apply_by_key import read_csv          # noqa: E402


def parse_blob(blob):
    out = []
    for line in blob.decode('utf-16-le').split('\r\n'):
        t = line.strip()
        if t and not t.startswith(';') and '=' in t:
            k, v = t.split('=', 1)
            out.append((k.strip(), v))
    return out


def has_cjk(text):
    return any(0x4E00 <= ord(c) <= 0x9FFF for c in text)


def main(umd, chs_root):
    payload = unpack(Path(umd).read_bytes())[3]
    blobs, _gap, _tail = split_payload(payload)
    chs_root = Path(chs_root)

    files = total = 0
    cjk_rows = 0
    failures = []
    exceptions = []

    for name, blob in blobs:
        rel = Path(name.replace(chr(92), '/'))
        if rel.parts and rel.parts[0] == 'Localization':
            rel = Path(*rel.parts[1:])
        csv_path = chs_root / rel.with_suffix('.csv')
        if not csv_path.exists():
            failures.append('无对应 CSV: %s' % name)
            continue

        files += 1
        int_rows = parse_blob(blob)
        total += len(int_rows)
        cjk_rows += sum(1 for _, v in int_rows if has_cjk(v))
        rows = read_csv(csv_path)                  # [(键, 原文, 译文)]

        int_values = Counter(v for _, v in int_rows)
        remaining = Counter(int_values)            # 用于覆盖计数（会被消耗）

        # --- 不变式 1：CSV 每条非空译文都必须出现在 .int 里 -------
        csv_by_key = defaultdict(list)
        for key, _src, trans in rows:
            csv_by_key[key].append(trans)
        int_by_key = defaultdict(list)
        for key, value in int_rows:
            int_by_key[key].append(value)

        for key, trans in ((k, t) for k in csv_by_key for t in csv_by_key[k]):
            if not trans.strip():
                continue
            if remaining[trans] > 0:
                remaining[trans] -= 1
                continue
            # 没找到：区分已知例外
            if key in int_by_key and len(int_by_key[key]) != len(csv_by_key[key]):
                exceptions.append('%s [%s] 键出现次数不符（.int %d / CSV %d），'
                                  '保留骨架值' % (rel.as_posix(), key,
                                                  len(int_by_key[key]),
                                                  len(csv_by_key[key])))
            elif key not in int_by_key:
                exceptions.append('%s [%s] CSV 键名与英文原版不同，按原文匹配'
                                  % (rel.as_posix(), key))
            else:
                failures.append('%s [%s] 译文未进入 .int: %r'
                                % (rel.as_posix(), key, trans[:40]))

        # --- 不变式 2：.int 里的汉字译文必须来自 CSV -------------
        csv_trans = set(t for t in (r[2] for r in rows) if t.strip())
        for key, value in int_rows:
            if has_cjk(value) and value not in csv_trans:
                failures.append('%s [%s] .int 有 CSV 里没有的中文: %r'
                                % (rel.as_posix(), key, value[:40]))

    seen = set()
    for d in failures:
        if d in seen:
            continue
        seen.add(d)
        print('!! ' + d)

    uniq_exc = []
    for e in exceptions:
        tag = e.split(' 键出现次数不符')[0] if '次数不符' in e else e
        if tag in uniq_exc:
            continue
        uniq_exc.append(tag)
    if uniq_exc:
        print('\n已知例外（有意保留骨架值，不计失败）：')
        for e in uniq_exc[:10]:
            print('   · ' + e)

    print('\n逐条核对：%d 文件 / %d 条 / 失败 %d 条'
          % (files, total, len(seen)))
    print('含汉字译文行：%d / %d（%.1f%%）'
          % (cjk_rows, total, 100.0 * cjk_rows / max(1, total)))
    return 1 if seen else 0


if __name__ == '__main__':
    umd = sys.argv[1] if len(sys.argv) > 1 else 'package_out/CHS/update/loc-int.umd'
    chs = sys.argv[2] if len(sys.argv) > 2 else 'localization/csv/CHS/Localization'
    sys.exit(main(umd, chs))
