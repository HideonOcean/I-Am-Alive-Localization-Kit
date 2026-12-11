# 02 · 文本链路：CSV ⇄ .int ⇄ loc-int.umd

> 唯一入口是 `scripts/loc_pipeline.py`。不要按行位置回填，也不要手工拼命令。

```bash
python scripts/loc_pipeline.py export   # loc-int.umd → .int → Paratranz CSV
python scripts/loc_pipeline.py apply    # CSV → .int → loc-int.umd
python scripts/loc_pipeline.py verify   # 成品逐条对照 + 字库覆盖 + 往返
```

---

## 1. 数据流

```
loc-int.umd
   │ export  (int_to_paratranz.py)
   ▼
csv/CHS/Localization/**.csv        三列：键值,原文,译文
   │ 译者编辑 / Paratranz
   │ apply   (apply_by_key.py + rebuild_loc.py build)
   ▼
loc-int.umd
   │ verify  (verify_loc_int.py + check_font_coverage.py + roundtrip)
   ▼
报告：未进入 .int 的译文 / 缺字 / 往返不一致
```

---

## 2. Paratranz CSV 规格

| 项 | 规格 |
| --- | --- |
| 列 | 3 列 `键值,原文,译文`，**无表头** |
| 编码 | UTF-8 **带 BOM** |
| 换行 | **LF**（不是 CRLF） |
| 引号 | `QUOTE_MINIMAL` |
| 第 2 列 | 英文原文（取自英文版 `.int` / CSV，而不是中文值） |
| 第 3 列 | 译文 |
| 重复键 | `#<n>`，n = 该键在 `.int` 中键值行序号 + 1 |
| 行序 | 唯一键在前、重复键在后，各自保持 `.int` 顺序 |
| Excel 防注入 | 以 `= + - @` 开头的内容加前导 `'` |
| 无译文 | 空值或 `ENTER_TEXT_HERE` → 只写两列 `键,原文` |

样例见 [`examples/sample.csv`](../examples/sample.csv)。

### 2.1 为什么 `#n` 是「+1」

等价于「在 `.int` 键值行前面补一行表头时该行的行号」。
实测样本 zip 的 226 条重复键全部吻合这一口径。

---

## 3. 回填规则（`apply_by_key.py`）

Paratranz 导出会重排行序，因此**必须按键名**：

| 情况 | 处理 |
| --- | --- |
| 唯一键 | 按键名直接定位 |
| 重复键 | 「CSV 第 n 次出现」↔「`.int` 第 n 次出现」 |
| 出现次数与 `.int` 不等 | **整键放弃**，保留骨架并告警 |
| 键名对不上 | 按英文原文匹配未被认领的键，唯一命中才采用 |
| 译文为空 | 保留骨架原值 |

写盘后自检：

1. 键序列不变；
2. 目标行的值等于 CSV 译文；
3. 其余行逐字节不变。

> 「出现次数不等就整键放弃」不是保守过度：Paratranz 按 key 去重时会留下
> 「原文来自一次出现、译文来自另一次」的混合行，强行回填会把译文写到错误位置。

---

## 4. 重复键规范化

`.int` 中同名键会跨 section 重复（如 `Achievements.int` 的每个成就都有 `[Title]`）。
`normalize_keys.py` 给同一文件内第 2 次及以后的重复键加 `#<行号>` 后缀，使全库唯一：

- 逐字节保留其余内容（BOM / 列引号风格 / 行尾）；
- 自检：非键列逐字节不变、键值唯一；
- 下游一律用 `base_key()` 去掉后缀再比较。

```bash
python scripts/normalize_keys.py --check
python scripts/normalize_keys.py --dry-run
python scripts/normalize_keys.py
```

---

## 5. 校验（`verify_loc_int.py`）

校验对象是**最终打包产物**，而不是回填逻辑的复述：

- CSV 每一条非空译文都必须出现在 `.umd` 中；
- `.umd` 中不得出现凭空生成的中文；
- 键与值必须来自同一来源；
- EPCK 往返一致。

配合 `check_font_coverage.py` 检查译文用字是否被字库覆盖。

---

## 6. 实测往返一致性

```
loc-int.umd → CSV(export) → .int(apply) → 与源 .int 比对
3,977 条，不一致 0 条
```

导出的 CSV 与 Paratranz 样本 zip 有 31/34 个文件**逐字节一致**，
其余 3 个的差异来自数据本身（样本导出早于修正），不是格式问题。

---

## 7. 常见错误

| 错误 | 后果 | 正确做法 |
| --- | --- | --- |
| 按行位置回填 | 行序一变整表错位 | 按键名 + 出现次序 |
| 用 `csv.DictReader` 读无表头 CSV | 首行被当表头，全部回退原文 | 先探测表头，再按列下标读 |
| 用 `rglob('*.csv')` 扫整个译文目录 | 把备份/轮次目录扫进来，字库虚增 | 限定基线目录 `Localization/` |
| 改译文时动了键值列 | 回填对不上 | 只改译文列，跑 `check_csv_parity.py` |
| 空译文当「未翻译」处理 | 清空已发布文本 | 保留骨架原值 |
