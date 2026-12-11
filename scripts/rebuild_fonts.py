# -*- coding: utf-8 -*-
"""
按已实机通过的 v7.2 配方重建 UI 字库，并生成新的 UI.umd。

固化规则（不要在命令行里临时改）：
  1. 字符集只从 CHS CSV 的「译文」列扫描，再并回英文原版 178 码点；
  2. 三档字号固定 69 / 31 / 24，图集固定 4096x2048 / 2048x1024 / 1024x1024；
  3. `table4.unk` 以「上一版实机可用」的描述符为逐码点模板；
     模板没有的新码点填本 face 众数 204 / 172 / 109；
  4. `Default.utx` 以上一版实机可用的成品为基底，只替换三张图集像素；
  5. 最后必须通过码点覆盖、像素一致、UTX 空变换、UEF 往返四项校验。

用法：
    python script/rebuild_fonts.py
    python script/rebuild_fonts.py --baseline backup/UI_v7_2_GOOD_1780DBF6_20261028.umd
    python script/rebuild_fonts.py --dry-run

默认输入/输出：
  CSV        localization/csv/CHS/Localization
  ENG 模板    package/ENG/UI.umd
  UTX 基底    backup/UI_v7_6_1543_0BCEEE2E_20261029.umd
  基线        backup/UI_v7_2_GOOD_1780DBF6_20261028.umd
  输出        package_out/CHS/UI.umd

注意：本脚本不改译文；只重建字库和 UI.umd。
"""
import argparse
import csv
import hashlib
import itertools
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / 'script'
sys.path.insert(0, str(SCRIPT))

import analyze_font as af
import pack_uef
import pack_utx
from dxt5_encode import encode_dxt5_alpha_only


def log(msg):
    print(msg, flush=True)


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def csv_charset(csv_root):
    """扫描 CHS CSV 的译文列，返回 (去重字符集, 行数)。

    兼容两种列结构（2026-10-29 起 CHS 被换成 Paratranz 三列导出）：
      · 四列带表头：键值 / 原文 / 译文 / 上下文  → 按 `译文` 列名取
      · 三列无表头：键值 / 原文 / 译文           → 按第 3 列（下标 2）取
    先判表头再决定，避免把上下文列也算进用字。
    """
    chars = set()
    rows = 0
    for path in sorted(Path(csv_root).rglob('*.csv')):
        with path.open(encoding='utf-8-sig', newline='') as f:
            reader = csv.reader(f)
            first = next(reader, None)
            if first is None:
                continue
            has_header = first[0].strip().lstrip('﻿') in ('键值', 'Key', 'key')
            if has_header:
                try:
                    col = [c.strip() for c in first].index('译文')
                except ValueError:
                    col = 2
                data = reader
            else:
                col = 2
                data = itertools.chain([first], reader)
            for row in data:
                rows += 1
                if len(row) > col:
                    chars.update(row[col].strip())
    chars = {c for c in chars if ord(c) >= 0x20 and not 0x7f <= ord(c) <= 0x9f}
    return chars, rows


def descriptor_codepoints(data):
    d = af.parse_descriptor(data)
    return d, set(d['codepoints'])


def uef_entry(data, name):
    info = pack_uef.parse(data)
    for n, off, size in info['entries']:
        if n == name:
            return off, size
    raise KeyError(name)


def descriptor_table4(data):
    d = af.parse_descriptor(data)
    pos = d['header_len'] + 2 + (d['count'] + 1) * 2 + d['count'] * 2 + 6
    values = {cp: data[pos + i * 2] for i, cp in enumerate(d['codepoints'])}
    return d, pos, values


def run(cmd, cwd=None):
    log('  $ ' + ' '.join(str(x) for x in cmd))
    subprocess.run([str(x) for x in cmd], cwd=str(cwd or ROOT), check=True)


def run_ffd_converter(cmd, cwd, output_path):
    """FFDConverter 写完后会执行 Console.ReadKey；无控制台时必然抛异常退出。

    只要目标文件存在且非空，就视为成功；这是工具本身的行为，不是构建失败。
    """
    log('  $ ' + ' '.join(str(x) for x in cmd))
    proc = subprocess.run([str(x) for x in cmd], cwd=str(cwd), check=False,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, encoding='utf-8', errors='replace')
    out = proc.stdout or ''
    if out:
        print(out.rstrip())
    p = Path(output_path)
    if not p.exists() or p.stat().st_size == 0:
        raise subprocess.CalledProcessError(proc.returncode, cmd, output=out)
    if proc.returncode != 0 and 'Cannot read keys' not in out:
        raise subprocess.CalledProcessError(proc.returncode, cmd, output=out)


def main():
    ap = argparse.ArgumentParser(description='按 v7.2 配方重建 UI 字库')
    ap.add_argument('--csv-root', default=str(ROOT / 'localization/csv/CHS/Localization'))
    ap.add_argument('--eng-ui', default=str(ROOT / 'package/ENG/UI.umd'))
    ap.add_argument('--utx-base',
                    default=str(ROOT / 'backup/UI_v7_6_1543_0BCEEE2E_20261029.umd'))
    ap.add_argument('--baseline', default=str(ROOT / 'backup/UI_v7_2_GOOD_1780DBF6_20261028.umd'))
    ap.add_argument('--font', default=str(ROOT / 'localization/SourceHanSansSC-VF.ttf'))
    ap.add_argument('--charset', default=str(ROOT / 'localization/charset_chs.txt'))
    ap.add_argument('--work', default=str(ROOT / 'temp/font_build'))
    ap.add_argument('--out', default=str(ROOT / 'package_out/CHS/UI.umd'))
    ap.add_argument('--dry-run', action='store_true', help='只扫描和打印计划，不写文件')
    ap.add_argument('--no-3dm', dest='include_3dm', action='store_false',
                    help='不并入 3DM 字库码点（默认**不并入**；3DM 版已归档，不再作为依据）')
    ap.add_argument('--no-baseline-cps', dest='include_baseline',
                    action='store_false',
                    help='不并入基线字库码点（默认并入）')
    ap.set_defaults(include_3dm=False, include_baseline=False)
    args = ap.parse_args()

    work = Path(args.work)
    if not work.is_absolute():
        work = ROOT / work

    log('== 1. 扫描 CHS 译文 ==')
    chs, rows = csv_charset(args.csv_root)
    log('  CSV 行 %d，去重字符 %d' % (rows, len(chs)))

    eng = Path(args.eng_ui).read_bytes()
    eng_info = pack_uef.parse(eng)
    eng_entries = {n: (o, s) for n, o, s in eng_info['entries']}
    eng_cps = set()
    for name in (
        "UI\\Common\\fonts\\Ford's_Folly_Latin.ffd",
        "UI\\Common\\fonts\\UbiGame_Text_TMP3_Latin.ffd",
        "Textures\\FLT-MenuSP-Fonts.utx",
    ):
        off, size = eng_entries[name]
        _, cps = descriptor_codepoints(eng[off:off + size])
        eng_cps |= cps

    # 字符集口径（v7.3）：CSV 译文 ∪ ENG 原版 ∪ 3DM 字库 ∪ 上一版基线字库。
    # 只取「CSV ∪ ENG」会漏掉两类字：
    #   · 3DM 文本用到的字（换用 3DM loc-int 做对照实验时整段空白）
    #   · 上一版已发布的字（换回旧字库做对照时会退字）
    def union_cps(ui_path):
        data = Path(ui_path).read_bytes()
        info = pack_uef.parse(data)
        entries = {n: (o, s) for n, o, s in info['entries']}
        acc = set()
        for name in (
            "UI\\Common\\fonts\\Ford's_Folly_Latin.ffd",
            "UI\\Common\\fonts\\UbiGame_Text_TMP3_Latin.ffd",
            "Textures\\FLT-MenuSP-Fonts.utx",
        ):
            off, size = entries[name]
            _, cps = descriptor_codepoints(data[off:off + size])
            acc |= cps
        return acc

    old_cps = union_cps(args.utx_base) if args.include_3dm else set()
    base_cps = union_cps(args.baseline) if args.include_baseline else set()
    desired = (chs | {chr(cp) for cp in eng_cps}
               | {chr(cp) for cp in old_cps}
               | {chr(cp) for cp in base_cps})
    log('  英文原版码点 %d，3DM 字库 %d，基线字库 %d，最终 %d'
        % (len(eng_cps), len(old_cps), len(base_cps), len(desired)))

    charset_text = ''.join(chr(cp) for cp in sorted(ord(c) for c in desired))
    if args.dry_run:
        log('  dry-run：字符集只打印，不写文件')
        return

    work.mkdir(parents=True, exist_ok=True)

    Path(args.charset).write_text(charset_text, encoding='utf-8-sig')
    log('  写出 %s' % args.charset)

    log('== 2. 栅格化三档字体 ==')
    # ⚠ 图集尺寸必须保持实机验证过的值（4096x2048 / 2048x1024 / 1024x1024）。
    # v7.3 曾把 tmp3 扩到 2048x1024 以容纳 1,727 码点，结果实机 GPF（§62）。
    # tmp3 在 1024x1024 下的实测上限是 1,611 字符（temp/find_tmp3_capacity.py），
    # 所以字符集必须控制在 1,611 以内——用 --no-3dm 把并集压到 1,546。
    tags = [
        ('chain', "Chainprinter", 69, 4096, 2048),
        # ford 档字号 31 -> 35（§112 实测）：以 ENG 拉丁大写字形高度为基准，
        # 31 渲染出 h=22，原版是 25，比值 1.136 -> 需 ≈35。
        # 用真实栅格化器验证过 35（乃至 36）在 2048x1024 上仍是单页（§114.10），
        # 墨迹占用从 57% 升到约 73%，无需扩容。
        ('ford', "Ford's Folly", 35, 2048, 1024),
        ('tmp3', 'UbiGame Text TMP3', 24, 1024, 1024),
    ]
    for tag, face, size, pw, ph in tags:
        outdir = work / tag
        run([
            'node', ROOT / 'tool/snowb-bmf/cli/bmf-generate.mjs',
            '--font', args.font,
            '--charset-file', args.charset,
            '--size', size,
            '--out', outdir,
            '--prefix', tag,
            '--name', face,
            '--page-width', pw,
            '--page-height', ph,
            '--padding', 1, '--spacing', 1, '--margin', 2,
        ], cwd=ROOT / 'tool/snowb-bmf')
        pages = list(outdir.glob('%s_*.png' % tag))
        if len(pages) != 1:
            raise SystemExit('%s 应只有 1 页，实际 %d 页' % (tag, len(pages)))

    log('== 3. 生成并后处理描述符 ==')
    tpl = {
        'chain': ROOT / 'package_out/ENG/UI_entries/UI_Common_fonts_Ford_s_Folly_Latin.ffd',
        'ford': ROOT / 'package_out/ENG/UI_entries/UI_Common_fonts_UbiGame_Text_TMP3_Latin.ffd',
        'tmp3': ROOT / 'package_out/ENG/UI_entries/Textures_FLT-MenuSP-Fonts.utx',
    }
    fills = {'chain': 204, 'ford': 172, 'tmp3': 109}
    # 3DM 描述符用于从可运行基线继承 unk；若基线是 v7.2，则它本身已包含正确值。
    baseline = Path(args.baseline).read_bytes()
    binfo = pack_uef.parse(baseline)
    bentries = {n: (o, s) for n, o, s in binfo['entries']}
    desc_name = {
        'chain': "UI\\Common\\fonts\\Ford's_Folly_Latin.ffd",
        'ford': "UI\\Common\\fonts\\UbiGame_Text_TMP3_Latin.ffd",
        'tmp3': 'Textures\\FLT-MenuSP-Fonts.utx',
    }

    ffd_dir = work / 'ffd'
    ffd_dir.mkdir(exist_ok=True)
    for tag, face, size, pw, ph in tags:
        tmpl = Path(tpl[tag])
        if tag == 'tmp3':
            tmpl = ffd_dir / 'tmp3_template.ffd'
            tmpl.write_bytes(Path(tpl[tag]).read_bytes())
        raw = ffd_dir / ('%s.raw.ffd' % tag)
        run_ffd_converter([
            'dotnet', ROOT / 'tool/FFDConverter/bin/FFDConverter.dll',
            '--fnt2ffd', '-v', 'IamAlive',
            '-f', tmpl, '-b', work / tag / ('%s.fnt' % tag),
            '-o', raw,
        ], cwd=ROOT / 'tool/FFDConverter/bin', output_path=raw)

        # 空白字形：空格/NBSP 用 5x5 透明框
        blank = ffd_dir / ('%s.blank.ffd' % tag)
        run([
            sys.executable, SCRIPT / 'fix_ffd_blanks.py', raw, blank,
            '--atlas-w', pw, '--atlas-h', ph, '--box', 5,
            '--spot-x', pw - 6, '--spot-y', ph - 8,
        ])

        # 拉丁步进对齐英文原版
        latin = ffd_dir / ('%s.latin.ffd' % tag)
        run([
            sys.executable, SCRIPT / 'align_latin_advance.py', blank,
            tpl[tag], latin,
        ])

        # 汉字步进统一为 v6/v7.2 实测值
        cjk = ffd_dir / ('%s.cjk.ffd' % tag)
        run([
            sys.executable, SCRIPT / 'fix_cjk_advance.py', latin, cjk,
            '--adv', {'chain': 91, 'ford': 50, 'tmp3': 84}[tag],
        ])

        # unk：以上一版实机可用描述符为逐码点模板
        off, size = bentries[desc_name[tag]]
        base_desc = baseline[off:off + size]
        fd, bpos, bvals = descriptor_table4(base_desc)
        cd = af.parse_descriptor(cjk.read_bytes())
        cpos = cd['header_len'] + 2 + (cd['count'] + 1) * 2 + cd['count'] * 2 + 6
        cb = bytearray(cjk.read_bytes())
        hit = miss = changed = 0
        for i, cp in enumerate(cd['codepoints']):
            if cp in bvals:
                val = bvals[cp]
                hit += 1
            else:
                val = fills[tag]
                miss += 1
            if cb[cpos + i * 2] != val:
                cb[cpos + i * 2] = val
                changed += 1
        final = ffd_dir / ('%s.final.ffd' % tag)
        final.write_bytes(bytes(cb))
        log('  %s: unk hit=%d miss=%d changed=%d' % (tag, hit, miss, changed))

    log('== 4. 编码 DXT5 并写回 UTX ==')
    from PIL import Image
    dxt5_dir = work / 'dxt5'
    dxt5_dir.mkdir(exist_ok=True)
    pix = {}
    for tag, face, size, pw, ph in tags:
        im = Image.open(work / tag / ('%s_0.png' % tag)).convert('RGBA')
        alpha = im.getchannel('A').tobytes()
        raw = encode_dxt5_alpha_only(alpha, pw, ph)
        p = dxt5_dir / ('%s.dxt5' % tag)
        p.write_bytes(raw)
        pix[tag] = raw
        log('  %s %dx%d -> %d bytes' % (tag, pw, ph, len(raw)))

    # 用上一版实机可用的 Default.utx 作结构基底（3DM 版已归档，不再作为依据）。
    # 实测：以 3DM 基底 与 以 v7.6 基底 repack 出的 Default.utx 逐字节相同。
    base3 = Path(args.utx_base).read_bytes()
    o3, s3 = next((o, s) for n, o, s in pack_uef.parse(base3)['entries']
                  if n == 'Textures\\FLT-MenuSP-Default.utx')
    changes = {
        "Chainprinter_Latin_1_l3d": (4096, 2048, pix['chain']),
        "Ford's_Folly_Latin_1_l3d": (2048, 1024, pix['ford']),
        "UbiGame_Text_TMP3_Latin_1_l3d": (1024, 1024, pix['tmp3']),
    }
    new_utx = pack_utx.repack(base3[o3:o3 + s3], changes)
    utx_path = work / 'Default_new.utx'
    utx_path.write_bytes(new_utx)
    if pack_utx.repack(new_utx, {}) != new_utx:
        raise SystemExit('UTX 空变换未逐字节还原')
    log('  Default.utx %d bytes' % len(new_utx))

    log('== 5. 重打 UI.umd ==')
    blobs = {}
    for name, off, size in eng_info['entries']:
        blobs[name] = eng[off:off + size]
    blobs['Textures\\FLT-MenuSP-Default.utx'] = new_utx
    for tag in ('chain', 'ford', 'tmp3'):
        blobs[desc_name[tag]] = (ffd_dir / ('%s.final.ffd' % tag)).read_bytes()
    out, _ = pack_uef.build(eng_info, blobs)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(out)
    log('  %s %d bytes' % (out_path, len(out)))

    log('== 6. 校验 ==')
    data = out_path.read_bytes()
    info = pack_uef.parse(data)
    if len(info['entries']) != 117:
        raise SystemExit('UEF 条目不是 117')
    if pack_uef.build(info, {n: data[o:o + s] for n, o, s in info['entries']})[0] != data:
        raise SystemExit('UEF 往返不一致')
    for tag in ('chain', 'ford', 'tmp3'):
        off, size = uef_entry(data, desc_name[tag])
        d, cps = descriptor_codepoints(data[off:off + size])
        if len(cps) != len(desired):
            raise SystemExit('%s 码点数不符' % tag)
        if not desired <= {chr(cp) for cp in cps}:
            raise SystemExit('%s 缺字符' % tag)
    final_off, final_size = uef_entry(data, 'Textures\\FLT-MenuSP-Default.utx')
    final_utx = data[final_off:final_off + final_size]
    final_h = pack_utx.parse(final_utx)
    final_tex = {t['name']: t for t in pack_utx.texture_info(final_utx, final_h)}
    for texname, tag in (
        ('Chainprinter_Latin_1_l3d', 'chain'),
        ("Ford's_Folly_Latin_1_l3d", 'ford'),
        ('UbiGame_Text_TMP3_Latin_1_l3d', 'tmp3'),
    ):
        t = final_tex[texname]
        got = final_utx[t['pixel_off']:t['pixel_off'] + t['pixel_len']]
        if got != pix[tag]:
            raise SystemExit('%s 像素与 DXT5 输入不一致' % texname)
    log('  OK: 117 条目，三档 %d 码点，覆盖完整' % len(desired))
    log('  SHA256 %s' % sha256(out_path))


if __name__ == '__main__':
    main()
