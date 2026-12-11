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
| **拾取弹框**里的宽字符不显示 | 这不是「中文」的问题。游戏原程序在该弹框的文本路径上只按**单字节**处理：**所有 ≥0x100 的码点都被替换成 `0x7F`**，因此中文等任何非 ASCII 字符都显示不出来——**仅限这个弹框**。其它 UI 的中文正常，字体数据本身一直是对的。 |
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

## 开源项目帮助来源（用在了什么问题）

本项目的格式认知与工具链建立在下列开源工作之上。
下表写明每个项目**具体解决了哪个问题**，而不只是「用过」。

| 项目 | 帮助解决的问题 |
| --- | --- |
| [gmutinel/misc-cpp](https://github.com/gmutinel/misc-cpp) | EPCK 头部长期解析错误。它的 Vash UMD 解包器给出了真实字段顺序——`0x10` 是 **1 字节 `Flags`**，不是 u32——页表因此可读，容器才能逐字节复现。 |
| [jonzlin95/UModel](https://github.com/jonzlin95/UModel) | `UnUbisoft.cpp` 独立佐证了同一套 EPCK 布局，并证明 `SaveUMDArchive` 是死代码。因此不再依赖 UModel 二进制，改为自写打包器。 |
| [epilx/FFDConverter](https://github.com/eprilx/FFDConverter) | `.fnt` ⇄ `.ffd` 转换。读源码发现它把 `table4.unk` 硬编码为 0——这正是启动闪退的原因。保留转换器，另加一步从可用样本回填该字节。 |
| [microsoft/DirectXTex](https://github.com/microsoft/DirectXTex) | `texconv` 是最初的 DDS 编码器，也暴露了本项目最大的坑：BC3/DXT5 的 **alpha 段被压成 255**，字形全部丢失。现在它只用于检查 DDS，字体改由自研 `dxt5_encode.py` 编码。 |
| [TsudaKageyu/minhook](https://github.com/TsudaKageyu/minhook) | ASI 补丁的 inline hook 引擎，用于修复「**≥0x100 的码点被替换成 0x7F**」导致的拾取弹框不显示中文。 |
| [ThirteenAG/Ultimate-ASI-Loader](https://github.com/ThirteenAG/Ultimate-ASI-Loader) | 它的 `update/` 虚拟覆盖目录实现了 **零覆盖** 部署：游戏读到汉化的 `UI.umd` / `loc-int.umd`，原文件一个不动。 |
| [SvenGDK/PS-Multi-Tools](https://github.com/SvenGDK/PS-Multi-Tools) | 用于查看、解包 PS3 PKG。读源码确认它 **只有 GUI、没有脚本入口**，所以 PS3 链路改用底层 CLI。 |
| [windsurfer1122/flatz-rif-rap-converters](https://github.com/windsurfer1122/flatz-rif-rap-converters) | `rap2rif` / `rap2rifkey`；其 AES + pbox 变换是「16 字节 RAP → HEN 可用的 RIF」的参考实现。 |
| [cfwprpht/Make_FSELF_GUI](https://github.com/cfwprpht/Make_FSELF_GUI) | 源码暴露了 `make_fself` 的命令行参数，证明 EBOOT 重签可以脚本化。我们据此判断**不需要重签**（补丁只换数据文件）。 |
| [bucanero/ps3iso-utils](https://github.com/bucanero/ps3iso-utils) | `makeps3iso` 提供了免交互的「文件夹 → ISO」命令（`-p0`、`-s`），是 PS3 打包路径的基础。 |
| [joxeankoret/diaphora](https://github.com/joxeankoret/diaphora) | 对 GOG 与 3DM 两个 exe 做函数级比对，帮助确认本地化差异只是**单个调用点修改**，不是大面积补丁。 |
| [x64dbg/x64dbg](https://github.com/x64dbg/x64dbg) | 动态调试并确认**拾取弹框里**宽字符丢失背后的字符转换调用链。 |
| **snowb-bmf** | TTF → BMFont 的栅格化与度量；内置的无头 CLI 基于它的库。 |
| **unumd**（Gildor UmdExtract） | 第二个独立解包器，用于交叉验证 EPCK 解析。只能解包，不能打包。 |

另外评估过 QuickBMS 与 XeNTaX 社区脚本，但 EPCK 需要「逐字节精确重建」而非仅提取，
因此未采用。完整清单（含**没有走通**的路线）见
[docs/07-tools-and-references.md](docs/07-tools-and-references.md)。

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
