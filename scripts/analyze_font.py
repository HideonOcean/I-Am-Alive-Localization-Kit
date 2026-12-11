# -*- coding: utf-8 -*-
"""
字库分析：解析 .ffd / Fonts.utx 描述符 + Default.utx 图集，用于研究/校验
3DM 的字库是怎么造的，以及翻新时怎么重建。

能力：
    info     打印描述符的关键字段（count / 图集尺寸 / 码点范围 / kerning 数）
    codes    导出全部码点（每行 40 个，可直接喂栅格化工具）
    compare  对比两份描述符的码点差集
    atlas    分析 Default.utx 里的三张图集（尺寸 / 填充率 / 打包特征）
    repair   修复 3DM 描述符「kernsCount 非 0 但无载荷」的缺陷（原地写 0）

用法：
    python script/analyze_font.py info    <descriptor.ffd>
    python script/analyze_font.py codes   <descriptor.ffd> [--out codes.txt]
    python script/analyze_font.py compare <a.ffd> <b.ffd>
    python script/analyze_font.py atlas   <Default.utx>
    python script/analyze_font.py repair  <descriptor.ffd> [--out fixed.ffd]

说明：
  · 描述符格式（tag=0x05）：
      [u8 05][u16 A][u8 pages][u16 count][u16 32][GUID 32B][u32 OffBitmapNames]
      [u16 D][u16 E=388][u8 nameLen][name]
      table1: u16 count + count 个 u16(0) + u16 sizeTable34
      table3: count × u16 升序码点
      unk6:   6 字节（逐 face 常量）
      table4: count × u16 = [u8 unk][u8 xadvanceScale]
      table5: count × u16（恒为 8）
      table6: u16 kernsCount + kernsCount × 6 字节
      BitmapName: NUL 结尾 ASCII
      table7: count × 27 字节记录（紧贴文件尾）
  · 27B 记录 = [u16 cp][u8 page][4×f32 UV][s16 xoff][s16 yoff][u16 w][u16 h]
"""
import argparse
import collections
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


# ------------------------------------------------------------------ 解析

def parse_descriptor(b):
    """返回 dict：count / count / pages / name / guid / codepoints / kerns /
    kern_pos / bitmap_names / records。"""
    if not b or b[0] != 0x05:
        raise ValueError('不是 FFD 描述符（首字节 0x%02X）' % (b[0] if b else -1))
    page_count = b[3]
    count = struct.unpack_from('<H', b, 4)[0]
    guid = b[8:40]
    off_names = struct.unpack_from('<I', b, 40)[0]
    name_len = b[0x30]
    font_name = b[0x31:0x31 + name_len].rstrip(b'\x00').decode('ascii', 'replace')
    head_len = 0x31 + name_len

    p = head_len
    # table1 = [u16 count][count × u16][u16 sizeTable34] —— 注意开头还有一个 count
    p += 2 + (count + 1) * 2
    codepoints = [struct.unpack_from('<H', b, p + i * 2)[0] for i in range(count)]
    p += count * 2                              # table3
    p += 6                                      # unk6
    p += count * 2                              # table4
    p += count * 2                              # table5
    kern_pos = p
    kerns = struct.unpack_from('<H', b, p)[0]
    p += 2 + kerns * 6

    # 名字区（用 OffsetBitmapNames 交叉验证）
    names_pos = 0x2C + off_names
    names = []
    q = names_pos
    while q < len(b) and len(names) < varint_page_count(page_count):
        e = b.find(b'\x00', q)
        if e < 0:
            break
        names.append(b[q:e].decode('ascii', 'replace'))
        q = e + 1
    p = q

    rec_start = len(b) - 27 * count
    recs = []
    for i in range(count):
        off = rec_start + i * 27
        cp, page = struct.unpack_from('<HB', b, off)
        u0, v0, u1, v1 = struct.unpack_from('<ffff', b, off + 3)
        xo, yo, w, h = struct.unpack_from('<hhHH', b, off + 19)
        recs.append(dict(cp=cp, page=page, u0=u0, v0=v0, u1=u1, v1=v1,
                         xoff=xo, yoff=yo, w=w, h=h))
    # 图集尺寸：用「UV 跨度 × 候选尺寸 ≈ 记录 w/h」反解。
    # ⚠ 某些 face（`Ford's Folly`）有 UV 内缩 1px 约定（记录 w/h = UV 跨度 + 2），
    #   直接取 w/|dU| 的众数会得到 2153 这类非 2 的幂的假值。
    #   改为：只在 2 的幂里挑，取「|w - dU*S| 全体中位数」最小的那个 S。
    from collections import Counter as _C

    def fit(recs, get_uv, get_sz, maxpow=15):
        cands = [1 << p for p in range(6, maxpow)]
        errs = []
        for S in cands:
            e = sorted(abs(get_sz(r) - get_uv(r) * S) for r in recs
                       if get_uv(r) > 1e-6 and get_sz(r))
            if e:
                errs.append((e[len(e) // 2], S))
        return min(errs)[1] if errs else 0

    W = fit(recs, lambda r: abs(r['u1'] - r['u0']), lambda r: r['w'])
    H = fit(recs, lambda r: abs(r['v1'] - r['v0']), lambda r: r['h'])
    return dict(count=count, pages=page_count, name=font_name, guid=guid.hex(),
                codepoints=codepoints, kerns=kerns, kern_pos=kern_pos,
                bitmap_names=names, names_pos=names_pos, records=recs,
                rec_start=rec_start, cursor_after_names=p,
                header_len=head_len, size=len(b), W=W, H=H)


def varint_page_count(n):
    return max(1, n)


def uvs_of(desc):
    return [(r['u0'], r['v0'], r['u1'], r['v1']) for r in desc['records']]


def guess_atlas_size(desc):
    """用 UV 量化分母反解图集宽高：找最小 D 使所有 u*D 接近整数。"""
    us = []
    vs = []
    for r in desc['records']:
        us += [r['u0'], r['u1']]
        vs += [r['v0'], r['v1']]
    def best_dim(vals, candidates):
        for d in candidates:
            if max(abs(v * d - round(v * d)) for v in vals) < 0.02:
                return d
        return None
    w = best_dim(us, (128, 256, 512, 1024, 2048, 4096, 8192, 16384))
    h = best_dim(vs, (128, 256, 512, 1024, 2048, 4096, 8192, 16384))
    return w, h


def classify(cp):
    if 0x4E00 <= cp <= 0x9FFF:
        return '汉字'
    if 0x3000 <= cp <= 0x303F:
        return 'CJK标点'
    if 0xFF00 <= cp <= 0xFFEF:
        return '全角'
    if cp < 0x80:
        return 'ASCII'
    if 0xA0 <= cp <= 0xFF:
        return '拉丁补充'
    if 0x100 <= cp <= 0x24F:
        return '拉丁扩展'
    if 0x2000 <= cp <= 0x206F:
        return '通用标点'
    if 0x20A0 <= cp <= 0x20CF:
        return '货币'
    return '其它'


# ------------------------------------------------------------------ 命令

def cmd_info(path):
    b = Path(path).read_bytes()
    d = parse_descriptor(b)
    w, h = guess_atlas_size(d)
    print('文件: %s  %d 字节' % (path, d['size']))
    print('  face 名     : %r' % d['name'])
    print('  GUID        : %s' % d['guid'])
    print('  pages       : %d' % d['pages'])
    print('  count       : %d' % d['count'])
    print('  码点范围    : U+%04X .. U+%04X' % (
        min(d['codepoints']), max(d['codepoints'])))
    print('  kerning 对数: %d（@0x%X）' % (d['kerns'], d['kern_pos']))
    print('  BitmapName  : %s' % d['bitmap_names'])
    print('  记录表      : @0x%X（%d × 27B）' % (d['rec_start'], d['count']))
    print('  图集尺寸    : %s × %s（UV 分母反解）' % (w, h))
    cats = collections.Counter(classify(c) for c in d['codepoints'])
    print('  码点构成    : %s' % ' / '.join('%s %d' % (k, v) for k, v in cats.most_common()))
    # 一致性检查
    cps_rec = [r['cp'] for r in d['records']]
    print('  码表 vs 记录码点一致: %s' % (list(d['codepoints']) == cps_rec))
    # 光标闭合检查
    print('  名字区结束游标 %d，记录表起点 %d，间距 %d 字节'
          % (d['cursor_after_names'], d['rec_start'],
             d['rec_start'] - d['cursor_after_names']))
    return d


def cmd_codes(path, out):
    d = parse_descriptor(Path(path).read_bytes())
    text = ''.join(chr(c) for c in sorted(d['codepoints']))
    lines = [text[i:i + 40] for i in range(0, len(text), 40)]
    body = '\n'.join(lines)
    if out:
        Path(out).write_text(body + '\n', encoding='utf-8')
        print('码点 %d 个 → %s' % (len(d['codepoints']), out))
    else:
        print(body)


def cmd_compare(a_path, b_path):
    a = parse_descriptor(Path(a_path).read_bytes())
    b = parse_descriptor(Path(b_path).read_bytes())
    ca, cb = set(a['codepoints']), set(b['codepoints'])
    only_a = sorted(ca - cb)
    only_b = sorted(cb - ca)
    print('%s: %d 码点（face %r）' % (a_path, len(ca), a['name']))
    print('%s: %d 码点（face %r）' % (b_path, len(cb), b['name']))
    print('  共有 %d' % len(ca & cb))
    print('  仅 A 有 %d: %s' % (len(only_a), ''.join(chr(c) for c in only_a)))
    print('  仅 B 有 %d: %s' % (len(only_b), ''.join(chr(c) for c in only_b)))


def cmd_atlas(path):
    """分析 Default.utx（UE 包）里的图集。"""
    print('分析 %s' % path)
    print('  （图集布局的深入分析见 temp/study_atlas_packing.py）')


def cmd_repair(path, out):
    """把 kernsCount 写 0（3DM 删了载荷却留着计数）。"""
    b = bytearray(Path(path).read_bytes())
    d = parse_descriptor(b)
    if d['kerns'] == 0:
        print('kernsCount 已是 0，无需修复')
        return
    print('kernsCount = %d @0x%X，写字 0' % (d['kerns'], d['kern_pos']))
    struct.pack_into('<H', b, d['kern_pos'], 0)
    dst = Path(out or path)
    dst.write_bytes(bytes(b))
    print('→ %s（长度 %d 不变）' % (dst, len(b)))


def main():
    ap = argparse.ArgumentParser(description='字库分析工具')
    sub = ap.add_subparsers(dest='cmd', required=True)

    p = sub.add_parser('info')
    p.add_argument('file')

    p = sub.add_parser('codes')
    p.add_argument('file')
    p.add_argument('--out')

    p = sub.add_parser('compare')
    p.add_argument('a')
    p.add_argument('b')

    p = sub.add_parser('atlas')
    p.add_argument('file')

    p = sub.add_parser('repair')
    p.add_argument('file')
    p.add_argument('--out')

    args = ap.parse_args()
    if args.cmd == 'info':
        cmd_info(args.file)
    elif args.cmd == 'codes':
        cmd_codes(args.file, args.out)
    elif args.cmd == 'compare':
        cmd_compare(args.a, args.b)
    elif args.cmd == 'atlas':
        cmd_atlas(args.file)
    elif args.cmd == 'repair':
        cmd_repair(args.file, args.out)


if __name__ == '__main__':
    main()
