# I Am Alive 汉化工具集

> 《我还活着》（Ubisoft，LEAD Engine）**PC（GOG）** 与 **PlayStation 3** 本地化的
> 逆向分析笔记与可复用工具链。
>
> English: [README.md](README.md)

本仓库**不是补丁下载**，也**不包含任何游戏素材**。
它记录 `.umd` 容器、位图字库与运行时编码路径的工作方式，并给出完成以下工作的 Python 工具：

1. 解包 / 重打包 `EPCK`、`UEF` 容器；
2. 把游戏文本导出为译者友好的 CSV，并**按键名**回填；
3. 用 TTF 重建位图字库（`UTX` 图集 + `FFD` 描述符）；
4. 运行时修正可执行文件的 UTF-16/UTF-8 转换（ASI + MinHook）；
5. 把同一套流程移植到 PS3 版。

整个项目可以看作 LEAD Engine 游戏本地化的一个**通用可行流程**案例：
**解包 → 翻译 → 造字库 → 重打包 → 校验**，每一步都有字节级格式说明。

---

## 值得关注的问题

| 问题 | 结论 |
| --- | --- |
| `loc-*.umd` 不是 ZIP | 它是 **EPCK** 容器：zlib 分页 + 变长 `FCompactIndex` 页表 + 内层文件表，可逐字节复现。 |
| `UI.umd` 不是 ZIP | 它是 **UEF** 容器（Scaleform/Flash 资源），目录在**文件尾部**，可逐字节复现。 |
| 中文显示不出来 | GOG 版 exe 在单字符转换处把**所有 ≥0x100 的码点替换成 `0x7F`**；字体数据本身一直是对的。 |
| 换图集尺寸会崩溃 | 引擎对**图集尺寸本身**敏感，不只是那几个尺寸字段；扩容不可行，只能削减字符集。 |
| 按字节替换文本会坏包 | 内层文件表存的是偏移，必须走工具重建。 |

PS3 可行性分析见 [docs/05-ps3-localization.md](docs/05-ps3-localization.md)，
完整缺陷记录见 [docs/06-bugs.zh-CN.md](docs/06-bugs.zh-CN.md)。

---

## 目录结构

```
docs/                          分析文档
  00-work-pipeline.zh-CN.md    工作链路 / 规则 / 关键数值（提炼版）
  01-umd-containers.md         EPCK 与 UEF 格式规范 + 工具用法
  02-text-pipeline.md          CSV ⇄ .int ⇄ .umd 工作流
  03-font-pipeline.md          TTF → BMFont → DDS/UTX → FFD → UI.umd
  04-pc-runtime-hook.md        ASI + MinHook UTF-8 桥
  05-ps3-localization.md       PS3 版分析与可行性
  06-bugs.zh-CN.md             缺陷记录（现象 / 根因 / 修复）
  07-tools-and-references.md   第三方工具与开源参考
scripts/                       Python 工具链
src/asi/                       运行时补丁 C 源码（MinHook）
examples/                      CSV 格式样例（虚构文本）
```

## 工具链

| 脚本 | 作用 |
| --- | --- |
| `loc_pipeline.py` | **统一入口**：`export` / `apply` / `verify` |
| `unpack_umd.py` | `.umd` 信息 / 解包 / 文本提取（EPCK + UEF） |
| `pack_epck.py` | EPCK 容器打包 / 解包 / 校验 |
| `pack_uef.py` | UEF 容器打包 / 解包 / 往返校验 |
| `pack_utx.py` | 图集替换（同步 8 个尺寸字段） |
| `rebuild_loc.py` | `.int` ⇄ EPCK `.umd`（`dump` / `build` / `roundtrip`） |
| `int_to_paratranz.py` | `.int` → 三列 Paratranz CSV |
| `apply_by_key.py` | CSV → `.int`，按「键名 + 出现次序」，行序无关 |
| `verify_loc_int.py` | 成品 `.umd` 逐条对照 CSV |
| `normalize_keys.py` | 重复键加 `#<n>` 后缀 |
| `check_csv_parity.py` | CHS / ENG 键值与原文一致性 |
| `export_txt.py` | CSV → 便于 diff 的纯文本 |
| `analyze_font.py` | 解析 `.ffd` / 字库 `.utx` 与图集 |
| `rebuild_fonts.py` | 字库总控：TTF → `UI.umd` |
| `dxt5_encode.py` | 自研 DXT5 编码器（只编码 alpha） |
| `check_font_coverage.py` | 缺字 / 冗余字审计 |
| `scan_charset.py` | 译文用字统计 |
| `apply_gog_to_ps3.py` | GOG 译文回填 PS3 版 |
| `parse_procmon.py` | ProcMon 日志 → 资源访问报告 |

常用命令：

```bash
# 文本
python scripts/loc_pipeline.py export
python scripts/loc_pipeline.py apply
python scripts/loc_pipeline.py verify

# 字库
python scripts/rebuild_fonts.py

# 容器自检（空变换必须逐字节还原）
python scripts/pack_uef.py roundtrip path/to/UI.umd
python scripts/rebuild_loc.py roundtrip path/to/loc-int.umd
```

环境：Python 3.9+（多数工具仅用标准库），读取 `.7z` 需要
[`py7zr`](https://pypi.org/project/py7zr/)。
字库构建另需 [docs/07-tools-and-references.md](docs/07-tools-and-references.md)
列出的外部工具。

## 格式速览

**EPCK**（`loc-*.umd`）

```
0x00 "EPCK"
0x04 u32 每页解压大小(131072)   0x08 u32 解压总大小
0x0C u32 页表偏移              0x10 u8  Flags(0x81 = 页表|zlib)
0x11 u32 页表字节数            0x15 u32 页表解压后大小
0x19 u32 页表压缩后大小        0x1D 页数 / 首个 FCompactIndex
     页表：[n][(压缩字节数, 标志)]  ← 变长整数
     数据：n 段 zlib 流首尾相接
```

**UEF**（`UI.umd`）

```
0x00..0x9844  文件头（名称/索引表）
              数据区，条目按绝对文件偏移寻址
              尾部目录：[偏移][大小][0][名长][名]
              全局尾：magic a3c5e39f | f1 | 总长 | 1 | 标识
```

**FFD**（字体描述符）：`table4 = count × [u8 unk][u8 xadvanceScale]`。
`unk` **不能为 0**，必须从可用描述符回填。

详见 [docs/01-umd-containers.md](docs/01-umd-containers.md)。

## 范围与版权

- 不包含任何游戏文件、导出的剧本文本或字体二进制。
  `examples/` 只演示 CSV 的**格式**，内容为虚构。
- 代码以 [MIT License](LICENSE) 发布。
- 游戏名称、商标与原始素材归各自权利人所有。本项目为非官方、非商业研究。
- 格式认知与多个开源实现交叉验证（`gmutinel/misc-cpp`、`jonzlin95/UModel`、
  `bucanero/ps3iso-utils` 等），见
  [docs/07-tools-and-references.md](docs/07-tools-and-references.md)。

## 状态

- PC：文本、字库、运行时补丁均已实机验证。
- PS3：容器已解析、字库已重建、成品已应用到本地目录；
  **扩容图集未实机验证**——使用前请读
  [docs/05-ps3-localization.md](docs/05-ps3-localization.md)。
