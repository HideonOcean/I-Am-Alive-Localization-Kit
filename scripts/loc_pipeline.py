# -*- coding: utf-8 -*-
"""本地化标准工作流（2026-10-29 定稿）：Paratranz CSV ⇄ .int ⇄ loc-int.umd

三条命令覆盖全过程，**这是唯一入口**，不要再手工拼链路：

    # ① 导出：补丁 loc-int.umd → .int → Paratranz 三列 CSV（可带 zip）
    python script/loc_pipeline.py export

    # ② 回填：Paratranz CSV → .int → loc-int.umd
    python script/loc_pipeline.py apply

    # ③ 校验：解包产物，逐条对照 CSV，并检查字库覆盖
    python script/loc_pipeline.py verify

数据流
------
    package_out/CHS/update/loc-int.umd
            │ export（int_to_paratranz）
            ▼
    localization/csv/CHS/Localization/**.csv      ← Paratranz 三列（键值,原文,译文）
            │ 人工/Paratranz 修订
            │ apply（apply_by_key，按键名 + 出现次序，行序无关）
            ▼
    temp/loc_int_out/Localization/**.int
            │ rebuild_loc build
            ▼
    package_out/CHS/update/loc-int.umd
            │ verify（verify_loc_int）
            ▼
    报告：缺字 / 未进 .int 的译文 / 字库覆盖

Paratranz CSV 规格（样本 `2026_10_29_20_00_20_97b211.zip` 实测）
--------------------------------------------------------------
· 3 列 `键值,原文,译文`，无表头
· UTF-8 + BOM，LF 换行，QUOTE_MINIMAL
· 第 2 列是**英文原文**（ENG 基准），第 3 列是中文译文
· 重复键加 `#<n>`，n = 该键在 .int 中第几条键值行 + 1
· 行序：唯一键在前、重复键在后，各自保持 .int 顺序
· 以 `= + - @` 开头的内容加单引号（Excel 防注入）
· 无译文的行（空 或 `ENTER_TEXT_HERE`）只写两列
"""
import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / 'script'
sys.path.insert(0, str(SCRIPT))

UMD = ROOT / 'package_out/CHS/update/loc-int.umd'
CSV_DIR = ROOT / 'localization/csv/CHS/Localization'
# 原文列的权威来源：原版 loc-int.umd 解包出的 .int（不是 ENG CSV，后者带 Excel 防注入引号）
ENG_INT = ROOT / 'package_out/ENG/loc-int_split/Localization'
INT_TPL = ROOT / 'package_out/ENG/loc-int_split/Localization'
WORK = ROOT / 'temp/loc_int_out'


def run(cmd):
    print('  $ ' + ' '.join(str(c) for c in cmd))
    subprocess.run([str(c) for c in cmd], cwd=str(ROOT), check=True)


def cmd_export(args):
    print('== 导出：%s → Paratranz CSV' % args.umd)
    cmd = [sys.executable, SCRIPT / 'int_to_paratranz.py',
           '--umd', args.umd, '--outdir', args.outdir, '--eng', args.eng]
    if args.zip:
        cmd.append('--zip')
        if args.zip_out:
            cmd += ['--zip-out', args.zip_out]
    run(cmd)


def cmd_apply(args):
    print('== 回填：%s → .int → %s' % (args.csvdir, args.umd))
    work = Path(args.work)
    target = work / 'Localization'
    run([sys.executable, SCRIPT / 'apply_by_key.py', args.csvdir, target,
         '--template', args.template])
    run([sys.executable, SCRIPT / 'rebuild_loc.py', 'build', work,
         args.umd, args.umd])


def cmd_verify(args):
    print('== 校验：%s' % args.umd)
    code = subprocess.run([sys.executable, SCRIPT / 'verify_loc_int.py',
                           args.umd, args.csvdir], cwd=str(ROOT)).returncode
    print()
    subprocess.run([sys.executable, SCRIPT / 'check_font_coverage.py',
                    '--ui', args.ui, '--csv-root', args.csvdir], cwd=str(ROOT))
    subprocess.run([sys.executable, SCRIPT / 'rebuild_loc.py', 'roundtrip',
                    args.umd], cwd=str(ROOT))
    return code


def main():
    ap = argparse.ArgumentParser(
        description='本地化标准工作流：Paratranz CSV ⇄ .int ⇄ loc-int.umd')
    sub = ap.add_subparsers(dest='cmd', required=True)

    e = sub.add_parser('export', help='loc-int.umd → Paratranz CSV')
    e.add_argument('--umd', default=str(UMD))
    e.add_argument('--outdir', default=str(CSV_DIR))
    e.add_argument('--eng', default=str(ENG_INT),
                   help='英文原文来源（原版 .int 目录为准）')
    e.add_argument('--zip', action='store_true', help='同时打包 Paratranz 风格 zip')
    e.add_argument('--zip-out', default=None)

    a = sub.add_parser('apply', help='Paratranz CSV → loc-int.umd')
    a.add_argument('--csvdir', default=str(CSV_DIR))
    a.add_argument('--umd', default=str(UMD))
    a.add_argument('--template', default=str(INT_TPL))
    a.add_argument('--work', default=str(WORK))

    v = sub.add_parser('verify', help='校验产物与 CSV、字库覆盖')
    v.add_argument('--umd', default=str(UMD))
    v.add_argument('--csvdir', default=str(CSV_DIR))
    v.add_argument('--ui', default=str(ROOT / 'package_out/CHS/update/UI.umd'))

    args = ap.parse_args()
    if args.cmd == 'export':
        cmd_export(args)
    elif args.cmd == 'apply':
        cmd_apply(args)
    else:
        return cmd_verify(args)


if __name__ == '__main__':
    sys.exit(main() or 0)
