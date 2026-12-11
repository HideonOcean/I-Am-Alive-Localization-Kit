# -*- coding: utf-8 -*-
"""
LEAD Engine 魔改 UE 包（FLT-MenuSP-Default.utx）解析 / 图集替换工具。

文件结构（2026-10 实测，ENG / 3DM 两版同构）：

    0x00  c1 83 2a 9e           PACKAGE_FILE_TAG
    0x04  u16 100, u16 97       版本号（非负 = UE3 之前）
    0x08  int32 100
    0x0C  int32 1
    0x10  u32 NameCount         21       0x14 u32 NameOffset  0x40
    0x18  u32 ExportCount       7        0x1C u32 ExportOffset  距尾 131
    0x20  u32 ImportCount       5        0x24 u32 ImportOffset  距尾 211
    0x28  u32 0                          0x2C u32 文件长度
    0x30  u32 0   0x34 u32 1   0x38 u32 7   0x3C u32 21

    名字表   [u8 长度][ANSI][NUL] ×21
    导入表   5 × 16 字节 = [u32 classPkg][u32 className][i32 outer][u32 objName]（都是名字索引）
    导出表   7 条，**变长**：[u16 serialSize][u32 flags][compact nameIdx]
             [compact ...][compact serialOffset]
    对象区   三张 _1_l3d 纹理 = [184 字节属性头][W×H 字节 DXT5/BC3 压缩像素]
             三个裸字体名 = 58 字节属性对象（不含像素）

    184 字节属性头关键字段：
        +12  u16 mip 数        +90  u32 USize        +110 u32 VSize
        +170 u16 mip 数（重复）

用法：
    python script\\pack_utx.py info      <Default.utx>
    python script\\pack_utx.py extract   <Default.utx> <outdir>
    python script\\pack_utx.py pixels    <Default.utx> <纹理名> <out.bin>
    python script\\pack_utx.py replace   <Default.utx> <纹理名> <新像素.bin> <out.utx>
    python script\\pack_utx.py roundtrip <Default.utx>
"""
import argparse
import os
import struct
import sys
from pathlib import Path

TAG = 0x9E2A83C1
TEXTURE_HEADER = 184


def u16(b, o):
    return struct.unpack_from('<H', b, o)[0]


def u32(b, o):
    return struct.unpack_from('<I', b, o)[0]


def put_u32(b, o, v):
    struct.pack_into('<I', b, o, v)


def rc(buf, o):
    """FCompactIndex 解码（有符号）"""
    v = buf[o] & 0x3F
    sign = -1 if (buf[o] & 0x80) else 1
    if not (buf[o] & 0x40):
        return sign * v, o + 1
    sh, i = 6, o + 1
    while True:
        c = buf[i]
        v |= (c & 0x7F) << sh
        sh += 7
        i += 1
        if not (c & 0x80):
            return sign * v, i


def read_names(b, off, count):
    names, p = [], off
    for _ in range(count):
        ln = b[p]
        if ln == 0:
            names.append('')
            p += 1
        else:
            names.append(b[p + 1:p + 1 + ln].rstrip(b'\x00').decode('latin-1'))
            p += 1 + ln
    return names, p


def parse(b):
    """返回 dict：header 字段 + names + imports + exports。"""
    if u32(b, 0) != TAG:
        raise ValueError('不是 UE 包（magic 0x%08X）' % u32(b, 0))
    h = {
        'name_count': u32(b, 0x10), 'name_off': u32(b, 0x14),
        'exp_count': u32(b, 0x18), 'exp_off': u32(b, 0x1C),
        'imp_count': u32(b, 0x20), 'imp_off': u32(b, 0x24),
        'file_total': u32(b, 0x2C),
    }
    names, names_end = read_names(b, h['name_off'], h['name_count'])
    h['names'] = names
    h['names_end'] = names_end

    imports = []
    for i in range(h['imp_count']):
        o = h['imp_off'] + i * 16
        cp, cn, outer, obj = struct.unpack_from('<IIiI', b, o)
        imports.append(dict(class_pkg=names[cp], class_name=names[cn],
                            outer=outer, obj=names[obj]))
    h['imports'] = imports

    # 导出表：按 [u16 serialSize][u32 flags][compact nameIdx] 逐条走
    exports = []
    p = h['exp_off']
    end = len(b)
    for i in range(h['exp_count']):
        start = p
        if p + 6 > end:
            break
        size = u16(b, p)
        flags = u32(b, p + 2)
        nidx, q = rc(b, p + 6)
        # 后续 compact 直到本记录结束。
        # 边界判据：下一条记录必定以 [u16 serialSize][u32 flags=7] 开头。
        vals = []
        while q < end:
            if end - q < 6:
                break
            if i + 1 < h['exp_count'] and u32(b, q + 2) == 7:
                break
            v, q = rc(b, q)
            vals.append(v)
        if i + 1 == h['exp_count']:
            while q < end:                     # 最后一条吞掉剩余 compact
                v, q = rc(b, q)
                vals.append(v)
        # 记录条数不足时，剩余字节归入后续记录（最后一条可能无 flags=7）
        if q <= start:
            q = end
            break
        # 实体字段在 vals 中：倒数第二个 = serialSize，最后一个 = serialOffset
        real_size = vals[-2] if len(vals) >= 2 else 0
        real_off = vals[-1] if vals else 0
        exports.append(dict(idx=i, name=names[nidx] if 0 <= nidx < len(names) else '?',
                            tag=size, real_size=real_size, real_off=real_off,
                            flags=flags, vals=vals, off=start, end=q))
        p = q
    h['exports'] = exports
    return h


def texture_info(b, h):
    """返回三条纹理对象的信息：name / size / offset / W / H / mip。"""
    out = []
    for e in h['exports']:
        if e['real_size'] <= TEXTURE_HEADER:
            continue
        off = e['real_off']
        if off <= 0 or off + e['real_size'] > len(b):
            continue
        USize = u32(b, off + 90)
        VSize = u32(b, off + 110)
        mip = u16(b, off + 12)
        out.append(dict(name=e['name'], size=e['real_size'], off=off,
                        W=USize, H=VSize, mip=mip,
                        pixel_off=off + TEXTURE_HEADER,
                        pixel_len=e['real_size'] - TEXTURE_HEADER))
    return out


# ------------------------------------------------------------------ 命令

def cmd_info(path):
    b = Path(path).read_bytes()
    h = parse(b)
    print('文件 %s  %d 字节' % (path, len(b)))
    print('  NameCount=%d ExpCount=%d ImpCount=%d  file_total=%d（校验 %s）'
          % (h['name_count'], h['exp_count'], h['imp_count'],
             h['file_total'], '通过' if h['file_total'] == len(b) else '不符'))
    print()
    print('  名字表 %d 个：%s' % (len(h['names']), ' '.join(h['names'])))
    print()
    print('  导入表 %d 条：' % len(h['imports']))
    for i, im in enumerate(h['imports']):
        print('    [%d] %s.%s  outer=%d  name=%s'
              % (i, im['class_pkg'], im['class_name'], im['outer'], im['obj']))
    print()
    print('  导出表 %d 条：' % len(h['exports']))
    tex = {t['name']: t for t in texture_info(b, h)}
    print('    %-4s %-32s %10s %10s %s' % ('#', '名字', 'size', 'offset', '尺寸'))
    for e in h['exports']:
        off = e['real_off']
        t = tex.get(e['name'])
        dim = '%dx%d mip%d' % (t['W'], t['H'], t['mip']) if t else '(属性对象)'
        print('    %-4d %-32s %10d %10d %s' % (e['idx'], e['name'], e['real_size'], off, dim))
    print()
    print('  像素区校验（每张 = 184B 头 + W×H 像素）:')
    for t in tex.values():
        calc = TEXTURE_HEADER + t['W'] * t['H']
        print('    %-32s size=%-8d 期望=%-8d %s'
              % (t['name'], t['size'], calc, 'OK' if t['size'] == calc else '不符'))


def safe(name):
    return name.replace('\\', '_').replace('/', '_').replace("'", '')


def cmd_extract(path, outdir):
    b = Path(path).read_bytes()
    h = parse(b)
    od = Path(outdir)
    od.mkdir(parents=True, exist_ok=True)
    for t in texture_info(b, h):
        pix = b[t['pixel_off']:t['pixel_off'] + t['pixel_len']]
        dst = od / ('%s_%dx%d.dxt5' % (safe(t['name']), t['W'], t['H']))
        dst.write_bytes(pix)
        print('  %-32s %8d 字节 → %s' % (t['name'], len(pix), dst.name))


DDS_HDR = 128
FOURCC_DXT5 = 0x35545844        # 'DXT5'（= BC3_UNORM）


def to_dds(w, h, pixels):
    """把 DXT5 像素封成标准 DDS（无 mipmap）。GIMP/Photoshop 可直接打开编辑。

    ⚠ 2026-10-26 更正：图集是 **DXT5/BC3**（16 B/4×4 块 = 1 B/px），不是 BC4。
    旧版把 FourCC 写成 `BC4U`（4 B/4×4 块 = 0.5 B/px），与实际写入的 W*H 字节矛盾，
    任何按头解码的工具（PIL/GIMP/texconv）都会解出错误图像。
    判据：pixel_len == W*H 恰好排除 BC4；每 16B 块后 8 字节是颜色段
    （3DM 版恒为 c0=0xFFFF / c1=0x0000 的纯白），符合 DXT5 的 alpha+color 双段结构。
    """
    hdr = bytearray(DDS_HDR)
    hdr[0:4] = b'DDS '
    struct.pack_into('<I', hdr, 4, 124)
    struct.pack_into('<I', hdr, 8, 0x1 | 0x4 | 0x1000 | 0x80000)
    struct.pack_into('<I', hdr, 12, h)
    struct.pack_into('<I', hdr, 16, w)
    struct.pack_into('<I', hdr, 20, w * h)          # 线性尺寸（block 压缩时 = 解压后字节数）
    struct.pack_into('<I', hdr, 28, 1)
    struct.pack_into('<I', hdr, 76, 32)
    struct.pack_into('<I', hdr, 80, 0x4)
    struct.pack_into('<I', hdr, 84, FOURCC_DXT5)
    struct.pack_into('<I', hdr, 104, 0x1000)
    return bytes(hdr) + pixels


def from_dds(dds, w, h):
    """从 DDS 取像素（跳过 128 字节头），校验尺寸。"""
    if dds[:4] != b'DDS ':
        raise ValueError('不是 DDS')
    dw, dh = struct.unpack_from('<II', dds, 16)[0], struct.unpack_from('<II', dds, 12)[0]
    if (dw, dh) != (w, h):
        raise ValueError('DDS 尺寸 %dx%d != 目标 %dx%d' % (dw, dh, w, h))
    pix = dds[DDS_HDR:]
    if len(pix) != w * h:
        raise ValueError('DDS 像素 %d 字节 != %d×%d' % (len(pix), w, h))
    return pix


def cmd_dds_export(path, outdir):
    """导出三张图集为标准 DDS。"""
    b = Path(path).read_bytes()
    h = parse(b)
    od = Path(outdir)
    od.mkdir(parents=True, exist_ok=True)
    for t in texture_info(b, h):
        pix = b[t['pixel_off']:t['pixel_off'] + t['pixel_len']]
        dst = od / ('%s_%dx%d.dds' % (safe(t['name']), t['W'], t['H']))
        dst.write_bytes(to_dds(t['W'], t['H'], pix))
        print('  %-34s %4dx%-5d %d 字节 → %s'
              % (t['name'], t['W'], t['H'], dst.stat().st_size, dst.name))


def cmd_dds_import(path, dds_file, out):
    """用编辑后的 DDS 回填（尺寸必须与目标一致）。"""
    b = Path(path).read_bytes()
    h = parse(b)
    dds = Path(dds_file).read_bytes()
    dw, dh = struct.unpack_from('<I', dds, 16)[0], struct.unpack_from('<I', dds, 12)[0]
    texs = texture_info(b, h)
    target = None
    for t in texs:
        if (t['W'], t['H']) == (dw, dh):
            target = t
            break
    if not target:
        raise SystemExit('没有 %dx%d 的纹理，可选: %s'
                         % (dw, dh, [(t['name'], t['W'], t['H']) for t in texs]))
    pix = from_dds(dds, target['W'], target['H'])
    out_b = bytearray(b)
    out_b[target['pixel_off']:target['pixel_off'] + target['pixel_len']] = pix
    Path(out).write_bytes(bytes(out_b))
    print('回填 %s（%dx%d，%d 字节）→ %s'
          % (target['name'], target['W'], target['H'], len(pix), out))


def cmd_pixels(path, texname, out):
    b = Path(path).read_bytes()
    h = parse(b)
    for t in texture_info(b, h):
        if t['name'] == texname or safe(t['name']) == safe(texname):
            Path(out).write_bytes(b[t['pixel_off']:t['pixel_off'] + t['pixel_len']])
            print('%s: %dx%d, %d 字节 → %s'
                  % (t['name'], t['W'], t['H'], t['pixel_len'], out))
            return
    sys.exit('找不到纹理 %r，可选: %s'
             % (texname, [t['name'] for t in texture_info(b, h)]))


def cmd_roundtrip(path):
    b = Path(path).read_bytes()
    h = parse(b)
    # 校验：导出表解析后游标应等于文件尾
    last = h['exports'][-1]['end']
    print('原文 %d 字节，导出表解析到 %d，差 %d：%s'
          % (len(b), last, len(b) - last,
             '闭合' if last == len(b) else '未闭合'))
    ok = all(t['size'] == TEXTURE_HEADER + t['W'] * t['H']
             for t in texture_info(b, h))
    print('三张纹理 size == 184 + W×H：%s' % ok)


def cmd_replace(path, texname, pixel_file, out):
    b = bytearray(Path(path).read_bytes())
    h = parse(b)
    texs = texture_info(b, h)
    target = None
    for t in texs:
        if t['name'] == texname or safe(t['name']) == safe(texname):
            target = t
            break
    if not target:
        sys.exit('找不到纹理 %r' % texname)
    pix = Path(pixel_file).read_bytes()
    if len(pix) != target['W'] * target['H']:
        sys.exit('%s 需要 %d 字节（%dx%d），实际 %d'
                 % (texname, target['W'] * target['H'], target['W'], target['H'], len(pix)))
    # 尺寸不变 → 直接原地替换
    b[target['pixel_off']:target['pixel_off'] + target['pixel_len']] = pix
    Path(out).write_bytes(bytes(b))
    print('替换 %s 的 %d 字节像素 → %s（文件长度不变 %d）' % (texname, len(pix), out, len(b)))

# ------------------------------------------------------------------ 重打包

def wc(value):
    """FCompactIndex 编码（非负）"""
    if value < 0:
        raise ValueError('只支持非负')
    if value < 0x40:
        return bytes([value])
    out = bytearray([0x40 | (value & 0x3F)])
    value >>= 6
    while value:
        out.append(0x80 | (value & 0x7F))
        value >>= 7
    out[-1] &= 0x7F
    return bytes(out)


def export_fields(b, h):
    """重解析导出表，返回每条导出的字段位置。

    [(dict(idx, name, size_pos, off_pos, size, off))]
    size_pos/off_pos 是「size/offset 的 compact 编码在文件中的起点」。
    """
    exp_off = h['exp_off']
    # ⚠ 导出表**不是到文件尾**：实测 Default.utx 尾部还有收尾字节
    #   （ENG: … 00 04 56 90 58 / 3DM: … 04 56 90 80 0b），且各条记录字段数不等
    #   （前 5 条各 9 个 compact 值，末条 18 个）。用 len(b) 当边界会把尾部数据
    #   当成字段解析，取到错误的 serialSize/serialOffset → 写坏导出表 → 游戏崩溃。
    #
    # 切分规则：非末条用「下一条起始特征 [u16 tag][u32 == 7]」判界；
    # 末条一直读到文件尾，但**只在末尾截掉已知的收尾零字节**。
    # serialSize/serialOffset 取「倒数第二个 / 最后一个」compact 值——
    # 已用 3DM 实文件核对：末条 -> (4, 11535382) 正确。
    fields = []
    p = exp_off
    for i in range(h['exp_count']):
        if p + 6 > len(b):
            break
        q = p + 6
        nidx, q = rc(b, q)
        vals, poss = [], []
        last = (i == h['exp_count'] - 1)
        limit = len(b) if last else None
        while q < len(b) and (limit is None or q < limit):
            if (not last) and len(b) - q >= 6 and u32(b, q + 2) == 7 and vals:
                break
            v, q2 = rc(b, q)
            if q2 == q or q2 > len(b):
                break
            vals.append(v)
            poss.append(q)
            q = q2
        if len(vals) < 2:
            break
        # 末条末尾的收尾字节会被多解成若干小值（如 …, 4, 0, 5, 0, 4, off）。
        # 真正的 serialSize/Offset 是「最后一个与前一条 offset 语义匹配」的两项；
        # 实测末条 vals[-1]=off、vals[-2]=size 恰好正确，无需额外裁剪。
        fields.append(dict(idx=i, name=h['names'][nidx],
                           size_pos=poss[-2], off_pos=poss[-1],
                           size=vals[-2], off=vals[-1]))
        p = q
    return fields


def repack(b, changes):
    """按 changes 重写整个包。

    changes = {纹理名: (新W, 新H, 像素 bytes 或 None)}
        None = 像素全零；None 尺寸用「新W×新H」。
    未列出的对象原样保留；所有 offset 与文件长度自动重算。
    """
    h = parse(b)
    tex_by_name = {t['name']: t for t in texture_info(b, h)}
    fields = export_fields(b, h)
    if not fields:
        raise ValueError('导出表解析失败')

    # ---- 属性对象（58B）的 seq → 纹理名 映射 ----
    # 属性对象里 +30/+39 存的是 W/256、H/256。这些对象有的在导出表里
    # （Ford's_Folly_Latin / UbiGame_Text_TMP3_Latin），有的只存在于两对象
    # 之间的 58 字节「间隙」中（Chainprinter_Latin），必须一起处理。
    # seq 与纹理**不同名**，用基准文件里 +30/+39 反推出的尺寸来绑定。
    seq_tex = {}
    for f in fields:
        if f['size'] == 58:
            blob = b[f['off']:f['off'] + 58]
            seq = blob[5]
            w = int.from_bytes(blob[30:32], 'little') * 256
            hh = int.from_bytes(blob[39:41], 'little') * 256
            for t in tex_by_name.values():
                if (t['W'], t['H']) == (w, hh):
                    seq_tex[seq] = t['name']
                    break
    # 间隙里的属性对象
    prev_end = None
    for f in sorted([x for x in fields if x['off'] > 0], key=lambda x: x['off']):
        if prev_end is not None and f['off'] - prev_end == 58:
            gap = b[prev_end:f['off']]
            w = int.from_bytes(gap[30:32], 'little') * 256
            hh = int.from_bytes(gap[39:41], 'little') * 256
            for t in tex_by_name.values():
                if (t['W'], t['H']) == (w, hh):
                    seq_tex[gap[5]] = t['name']
                    break
        prev_end = f['off'] + f['size']

    # 按文件顺序排，只处理有 offset 的对象
    order = sorted([f for f in fields if f['off'] > 0], key=lambda f: f['off'])
    first_off = order[0]['off']

    plan = []
    delta = 0
    for f in order:
        t = tex_by_name.get(f['name'])
        eff_off = f['off'] + delta
        if t and t['off'] == f['off'] and t['name'] in changes:
            nW, nH, pix = changes[t['name']]
            nsize = TEXTURE_HEADER + nW * nH
            if pix is None:
                pix = bytes(nW * nH)
            if len(pix) != nW * nH:
                raise ValueError('%s 像素应为 %d 字节，实际 %d'
                                 % (t['name'], nW * nH, len(pix)))
            plan.append(dict(f=f, size=nsize, off=eff_off, W=nW, H=nH,
                             pix=pix, is_tex=True))
            delta += nsize - f['size']
        else:
            plan.append(dict(f=f, size=f['size'], off=eff_off,
                             W=None, H=None, pix=None, is_tex=False))

    # 1) 数据区：**按绝对偏移拼接，保留对象之间的间隙**
    #    ⚠ 对象并非首尾相接：ENG 原版在 0xB03DC..0xB0416 有 58 字节间隙
    #      （UbiGame_Text_TMP3_Latin 结束 721,884 → Chainprinter_Latin 起始 721,942）。
    #    旧实现按对象依次追加会吞掉该间隙 → 文件短 58 字节 → 导出表偏移与实际
    #    数据错位 → 游戏 General protection fault。
    out = bytearray(b[:first_off])
    cursor_src = first_off              # 源文件里已经消费到的位置
    for x in plan:
        src_start = x['f']['off']
        if src_start > cursor_src:
            # ⚠ 「间隙」里其实住着**第三个属性对象**（Chainprinter）：
            #   它没有独立导出条目，只以 58 字节裸数据夹在两个对象之间。
            #     ENG 721884..721942 / 3DM 11535324..11535382
            #   结构与其它属性对象相同：+5 = 序号，+30 = W/256，+39 = H/256。
            #   只原样复制会让 Chainprinter 的尺寸停在旧值 → 游戏崩溃。
            gap = bytearray(b[cursor_src:src_start])
            if len(gap) == 58:
                gname = seq_tex.get(gap[5])
                if gname in changes:
                    gW, gH, _ = changes[gname]
                    struct.pack_into('<H', gap, 30, gW // 256)
                    struct.pack_into('<H', gap, 39, gH // 256)
            out += gap
        src = b[src_start:src_start + x['f']['size']]
        cursor_src = src_start + x['f']['size']
        if x['is_tex']:
            hdr = bytearray(src[:TEXTURE_HEADER])
            # ⚠ 184 字节属性头里有 6 个字段随纹理尺寸变化，**必须全改**。
            # 只改 +90/+110 会让游戏崩溃（General protection fault）：引擎按 +168
            # 声明的字节数读 bulk 数据，与实际像素量不符 → 越界。
            # 公式已在 ENG(256/512/256) 与 3DM(2048/4096/1024) 六张纹理上 24/24 验证：
            #   +12  = 0x40000 + W*H/65536      （mip/尺寸编码，低 16 位 = mip 等标志）
            #   +88  = (W << 16) | 0x4017
            #   +90  = W                        （USize）
            #   +108 = (H << 16) | 0x4017
            #   +110 = H                        （VSize）
            #   +168 = W * H                    （bulk 数据字节数 —— 崩溃根因）
            struct.pack_into('<I', hdr, 12, 0x40000 + (x['W'] * x['H']) // 65536)
            struct.pack_into('<I', hdr, 88, (x['W'] << 16) | 0x4017)
            struct.pack_into('<I', hdr, 90, x['W'])
            struct.pack_into('<I', hdr, 108, (x['H'] << 16) | 0x4017)
            struct.pack_into('<I', hdr, 110, x['H'])
            struct.pack_into('<I', hdr, 168, x['W'] * x['H'])
            out += hdr
            out += x['pix']
        else:
            # ⚠ 58 字节的「裸字体名」属性对象里也嵌着尺寸（单位 = 256 像素）：
            #   +28: u16 固定标记 0x0022
            #   +30: u16 = W / 256
            #   +37: u16 固定标记 0x0022
            #   +39: u16 = H / 256
            # 实测：Ford  ENG 256x512 -> (+30)=1 (+39)=2；3DM 2048x1024 -> 8, 4
            #       TMP3  ENG 256x256 -> 1, 1；         3DM 1024x1024 -> 4, 4
            # 命名规则：属性对象名 = 纹理名去掉 "_1_l3d" 后缀。
            # 不更新会让引擎按旧尺寸装载纹理 → 花屏 / General protection fault。
            if len(src) == 58:
                mname = seq_tex.get(src[5])
                if mname in changes:
                    mW, mH, _ = changes[mname]
                    src = bytearray(src)
                    struct.pack_into('<H', src, 30, mW // 256)
                    struct.pack_into('<H', src, 39, mH // 256)
                    src = bytes(src)
            out += src

    # 2) 导出表：替换 size / offset 的 compact 字段
    #    注意：改图集尺寸会让 serialSize 从 3 字节 compact 变成 4 字节（≥2^18），
    #    所以必须**变长拼接**而不是原位等长替换。从后往前改，前面记录的 pos 才不会漂移。
    #
    #    ⚠ seg 必须从「导入表起点」开始截，不能从 exp_off 截——实测布局是
    #      [名字表][数据区(含全部对象)][导入表 5×16][导出表][EOF]
    #    数据区循环已把**所有**对象（含最后的 58B 属性对象）写进 out，
    #    所以 seg 只能装 [导入表 + 导出表]，不能再带对象区，
    #    否则对象会被写两遍 → 导入表位置提前、覆盖末尾对象 → 引擎解析失败。
    seg_start = h['imp_off']
    seg = bytearray(b[seg_start:])
    edits = []
    for x in plan:
        f = x['f']
        edits.append((f['size_pos'] - seg_start, f['size'], x['size']))
        edits.append((f['off_pos'] - seg_start, f['off'], x['off']))
    edits.sort(key=lambda e: -e[0])
    for pos, old_val, new_val in edits:
        old_b = wc(old_val)
        new_b = wc(new_val)
        if seg[pos:pos + len(old_b)] != old_b:
            raise ValueError('导出表偏移错位 @0x%X（期望 %s，实际 %s）'
                             % (pos, old_b.hex(), seg[pos:pos + len(old_b)].hex()))
        seg[pos:pos + len(old_b)] = new_b

    # 3) 导入表 / 导出表偏移是**文件绝对偏移**，对象区变长后必须整体平移。
    #    实测布局：[名字表][数据区(含全部对象)][导入表 5×16][导出表][EOF]
    #      ENG: 末对象结束 721,942 < imp 721,946 < exp 722,026 < EOF 722,157
    #    seg = [imp_off .. EOF]，所以 out 里导入表起点 = len(out) 写之前的值。
    new_imp_off = len(out)
    out += seg
    n_new = len(out)
    new_exp_off = new_imp_off + (h['exp_off'] - seg_start)
    struct.pack_into('<I', out, 0x1C, new_exp_off)
    struct.pack_into('<I', out, 0x24, new_imp_off)
    struct.pack_into('<I', out, 0x2C, n_new)
    return bytes(out)


def main():
    ap = argparse.ArgumentParser(description='LEAD 魔改 UE 包（Default.utx）工具')
    sub = ap.add_subparsers(dest='cmd', required=True)

    for name in ('info', 'roundtrip'):
        p = sub.add_parser(name)
        p.add_argument('file')

    p = sub.add_parser('extract')
    p.add_argument('file')
    p.add_argument('outdir')

    p = sub.add_parser('pixels')
    p.add_argument('file')
    p.add_argument('texname')
    p.add_argument('out')

    p = sub.add_parser('replace')
    p.add_argument('file')
    p.add_argument('texname')
    p.add_argument('pixels')
    p.add_argument('out')

    p = sub.add_parser('resize')
    p.add_argument('file')
    p.add_argument('texname')
    p.add_argument('w', type=int)
    p.add_argument('h', type=int)
    p.add_argument('out')

    p = sub.add_parser('dds-export')
    p.add_argument('file')
    p.add_argument('outdir')

    p = sub.add_parser('dds-import')
    p.add_argument('file')
    p.add_argument('dds')
    p.add_argument('out')

    args = ap.parse_args()
    if args.cmd == 'info':
        cmd_info(args.file)
    elif args.cmd == 'roundtrip':
        cmd_roundtrip(args.file)
    elif args.cmd == 'extract':
        cmd_extract(args.file, args.outdir)
    elif args.cmd == 'pixels':
        cmd_pixels(args.file, args.texname, args.out)
    elif args.cmd == 'replace':
        cmd_replace(args.file, args.texname, args.pixels, args.out)
    elif args.cmd == 'resize':
        b = Path(args.file).read_bytes()
        out = repack(b, {args.texname: (args.w, args.h, None)})
        Path(args.out).write_bytes(out)
        print('调整 %s 为 %dx%d → %s（%d 字节，原 %d）'
              % (args.texname, args.w, args.h, args.out, len(out), len(b)))
    elif args.cmd == 'dds-export':
        cmd_dds_export(args.file, args.outdir)
    elif args.cmd == 'dds-import':
        cmd_dds_import(args.file, args.dds, args.out)


if __name__ == '__main__':
    main()
