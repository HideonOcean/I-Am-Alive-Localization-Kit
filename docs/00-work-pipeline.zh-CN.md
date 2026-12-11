# I Am Alive 汉化工程 · 工作要点

> **本文件的唯一职责**：记录**结论、工作链路、SOP、关键数值、禁忌**。
> 逐轮过程与历史讨论不在此处，见 `backup/_retired_20261211/`；
> 缺陷与修复过程见 `工作记录.md`（只记 bug）。
>
> 项目：《I Am Alive》（我还活着）PC GOG 版 + PS3 欧版（试玩）本地化
> 引擎：LEAD Engine（Ubisoft，.umd 容器 + EPCK/UEF 封装）
> 最后整理：2026-12-11
>
> **阅读提示**：本文中的 `package/`、`backup/`、`localization/` 等路径指原始工作目录，
> 仓库只保留了 `scripts/`、`src/` 与 `docs/`。格式与流程说明不受影响。

---

## 0. 项目定位与现状

| 项 | 内容 |
| --- | --- |
| 基准原文 | `package/ENG/loc-int.umd`（3,977 键，34 个 `.int`） |
| 语意参考 | `package/FR/loc-fra.umd`（法语，只作语气/人称参考，不作字面依据） |
| 译文交换格式 | Paratranz 三列 CSV（键值,原文,译文）→ `localization/csv/CHS/` |
| 成品（PC） | `package_out/CHS/`：`UI.umd` + `update/loc-int.umd` + ASI 插件 |
| 成品（PS3） | `PS3/备用/`：`UI_PS3_CHS.umd` + `loc-int.umd` |
| 字库版本 | **v7.6**，1,543 码点，SHA256 `0BCEEE2E…` |

### 0.1 PC 最终交付形态（已实机验证）

**GOG 原版 + ASI Loader + 本插件，游戏本体文件零覆盖。**

```
游戏目录/
  IAmAlive_game.exe          原版，不改
  UI.umd                     原版，不改
  loc-int.umd                原版，不改
  dinput8.dll                Ultimate ASI Loader
  IAA_Hide0n0cean_CHS.asi    本插件（UTF-8 往返修复 + AOB 定位）
  update/
    UI.umd                   v7.6 重建字库（虚拟覆盖）
    loc-int.umd              我方译文（虚拟覆盖）
```

删除 `update/` 与两个 DLL 即完全还原，不触碰任何原始文件。

> 3DM 的 `exe` 已不再需要。补丁只依赖 ASI 的 `update\` 虚拟覆盖目录。

---

## 1. 目录与命名规范

| 目录 | 放什么 | 不放什么 |
| --- | --- | --- |
| `temp/` | 临时文件、中间产物、一次性探测脚本 | 任何唯一副本 |
| `script/` | 可复用脚本（带中文注释与「用法」） | 一次性试验脚本 |
| `package/` | 游戏/补丁原始只读素材、第三方源码包 | 生成物 |
| `package_out/` | 解包/打包产物（可重建） | 原始素材 |
| `backup/` | 原始文件、改动前副本、历史版本 | 可重建的中间产物 |
| `tool/` | 第三方工具二进制/源码 | 自研脚本 |
| `localization/` | 译文 CSV/TXT、字库素材、研究文档 | 生成物 |
| `PS3/` | PS3 平台全部分析与产物 | PC 平台内容 |

工作规则：

1. 原始文件只读；任何改动前先在 `backup/` 留档。
2. 所有命令、结果、哈希写入 `工作记录.md`（只记 bug 与修复）。
3. 结论、SOP、数值写入本文件。
4. 临时脚本用完即清，长期复用的才进 `script/`。

---

## 2. 工作链路总图

```
                    ┌─────────────────────────────────────────────┐
   PC 文本           │  loc-int.umd ⇄ .int ⇄ Paratranz CSV          │
                    └─────────────────────────────────────────────┘
                            export / apply / verify
                                    │
   PC 字库           ┌─────────────────────────────────────────────┐
                    │  TTF → .fnt+PNG → .ffd → DXT5 → UTX → UI.umd │
                    └─────────────────────────────────────────────┘
                                    │
   PC 运行时         ┌─────────────────────────────────────────────┐
                    │  ASI Loader + .asi：修 UTF-16/UTF-8 往返      │
                    │  + update\ 虚拟覆盖                            │
                    └─────────────────────────────────────────────┘
                                    │
   PS3              ┌─────────────────────────────────────────────┐
                    │  同一套 EPCK/UEF 工具；换 4 个字库条目         │
                    │  + 回填 GOG 译文；pkg/ISO 见 §7               │
                    └─────────────────────────────────────────────┘
```

---

## 3. 容器格式要点

### 3.1 EPCK（本地化文本 `loc-*.umd`）

```
0x00  "EPCK"
0x04  u32  BufferSize        每页解压大小 = 131072
0x08  u32  FileSize          解压总大小
0x0C  u32  SizeTableStart    页表描述起点
0x10  u8   Flags             0x81 = 页表描述块 | ZLIB
0x11  u32  DataSkip          整张页表字节数
0x15  u32  TableSizeUncompr  页表解压后大小
0x19  u32  TableSizeCompr    0 = 页表原样存放
0x1D       页数（同时是页表第一个 FCompactIndex 变长整数）
      页表：[n][每页 (压缩字节数, 标志)]，全部为 FCompactIndex 变长整数
数据区：n 段 zlib 流首尾相接，每段解压 131072（末页取剩余）
```

解压体结构：

```
[UTF-16-LE 文本正文] [1B 0x22 分隔符]
[内层文件表 n 条：[u8 名长含NUL][名][u32 偏移][u32 大小][u32 0]]
[20B 尾：magic a3c5e39f | u32 正文长 | u32 总长 | u32 1 | u32 0 | u32 标识]
```

要点：
- 页表**变长**，数据起点 = 解完 n 组后的游标，**不能按 `0x1E + 4n` 算**。
- 尾部标识**不被校验**。
- 改文本必须重算内层文件表偏移 → 用 `rebuild_loc.py`，**禁止**按字节 replace。

工具：`unpack_umd.py`、`pack_epck.py`、`rebuild_loc.py`（`dump` / `build` / `roundtrip`）。

### 3.2 UEF（UI 资源包 `UI.umd`）

```
0x00..0x9844   文件头（38,980B，"UEF\x08" + 索引/名称表）→ 原样保留
0x9844..      数据区：条目按 offset 排布
              未登记间隙（ENG 有一个 384,745B 内嵌 UE 包）
              尾部目录：[u32 off][u32 size][u32 0][u8 名长含NUL][名+NUL]
              全局尾：magic a3c5e39f | f1 | 总长 | 1 | 标识
```

要点：
- 目录在**文件尾部**，靠「最长平铺链」定位；记录长度 = `13 + 名长`。
- 条目 offset 是**文件绝对偏移**，改任一条目大小 → 其后全部重算（`pack_uef.py build` 已处理）。
- 条目类型：`.utx` / `.feu` / `.xml` / `.ffd`。

黄金测试：把 3DM 的 4 个字体条目塞回 ENG 容器 → 输出与官方 3DM `UI.umd` **逐字节相同**。

### 3.3 UTX（魔改 UE 纹理包 `FLT-MenuSP-*.utx`）

- 内含 DXT5 图集与导出表；图集尺寸变化必须改 **8 个字段**（见 §5.4）。
- `pack_utx.py repack` 自检：**空变换必须逐字节还原原文件**。

### 3.4 FFD（字体描述符）

- `table4` = `count × [u8 unk][u8 xadvanceScale]`。
- `unk` 语义未解，但**必须从可用样本回填**（`=0` 必崩）。
- 纵向度量只有 `yoff` / `h`，无独立字段。

---

## 4. 文本链路 SOP（唯一入口）

```bash
# ① 导出：loc-int.umd → .int → Paratranz 三列 CSV
python script/loc_pipeline.py export

# ② 回填：CSV → .int → loc-int.umd
python script/loc_pipeline.py apply

# ③ 校验：逐条对照 + 字库覆盖 + EPCK 往返
python script/loc_pipeline.py verify
```

### 4.1 Paratranz CSV 规格

| 项 | 规格 |
| --- | --- |
| 列 | 3 列 `键值,原文,译文`，**无表头** |
| 编码 | UTF-8 **带 BOM** |
| 换行 | **LF** |
| 引号 | `QUOTE_MINIMAL` |
| 重复键 | `#<n>`，n = 该键在 `.int` 中键值行序号 + 1 |
| 行序 | 唯一键在前、重复键在后 |
| Excel 防注入 | `= + - @` 开头加前导 `'` |
| 空译文 | 只写两列 `键,原文` |

### 4.2 回填规则（`apply_by_key.py`）

| 情况 | 处理 |
| --- | --- |
| 唯一键 | 按键名定位 |
| 重复键 | 「CSV 第 n 次」↔「.int 第 n 次」 |
| 出现次数不等 | **整键放弃**，保留骨架并告警 |
| 键名对不上 | 按英文原文匹配，唯一命中才采用 |
| 译文为空 | 保留骨架原值 |

写盘自检：键序列不变、目标行值正确、其余行逐字节不变。

### 4.3 键值规范化

`.int` 内同名键会跨 section 重复（`Achievements.int` 等）。
`normalize_keys.py` 给重复键加 `#<n>` 后缀使全库唯一；下游一律用 `base_key()` 去后缀比对。

---

## 5. 字库链路 SOP

### 5.1 数据流

```
CHS CSV 译文列 ──scan_charset.py/rebuild_fonts.py──▶ 码点集 (∪ 英文 178)
        │ 思源黑体 SourceHanSansSC-VF.ttf
        │ ① snowb-bmf CLI（TTF → .fnt + PNG）
        │ ② DXT5 自研编码器 dxt5_encode.py（禁止 texconv 编码）
        │ ③ pack_utx.py repack（写入 Default.utx，8 字段联动）
        │ ④ FFDConverter --fnt2ffd + patch unk
        ▼
   pack_uef.py build → UI.umd（只换 4 个条目）
```

一条命令：`python script/rebuild_fonts.py`（参数固化在脚本内，勿临时改）。

### 5.2 UI.umd 只有 4 个条目会变

| 条目 | 作用 |
| --- | --- |
| `Ford's_Folly_Latin.ffd` | Chainprinter 等宽字的描述符 |
| `UbiGame_Text_TMP3_Latin.ffd` | 正文描述符 |
| `FLT-MenuSP-Fonts.utx` | 描述符配套 |
| `FLT-MenuSP-Default.utx` | 三张图集本体 |

其余 113 个条目逐字节不变 → 布局问题**不可能**出在 `.feu`/`.xml`。

### 5.3 图集尺寸

| face | 描述符 | ENG 原版 | 3DM | 我方 v7.6 |
| --- | --- | ---: | ---: | ---: |
| Chainprinter | `Ford's_Folly_Latin.ffd` | 512×1024 | 4096×2048 | 4096×2048 |
| Ford's Folly | `UbiGame_Text_TMP3_Latin.ffd` | 256×512 | 2048×1024 | 2048×1024 |
| UbiGame TMP3 | `FLT-MenuSP-Fonts.utx` | 256×256 | 1024×1024 | **1024×1024** |

**tmp3 1024×1024 容量上限 = 1,611 字符**；当前 1,543，余 68。
扩容（2048×1024）经 v7.3 与 P5 两次实测**均失败**（GPF / 挂死）→ **只能削字符集，不能扩图集**。

### 5.4 ⚠ 换图集尺寸必须改的 8 个字段

纹理对象内 6 个：

| 偏移 | 公式 |
| --- | --- |
| `+12` | `0x40000 + W*H/65536` |
| `+88` | `(W << 16) \| 0x4017` |
| `+90` | `W` |
| `+108` | `(H << 16) \| 0x4017` |
| `+110` | `H` |
| `+168` | `W * H` ← 引擎读 bulk 字节数，漏改必 GPF |

58 字节属性对象内 2 个（`+30 = W/256`，`+39 = H/256`），其中 **seq=2 藏在两个对象的间隙里**，按导出表遍历会漏。

### 5.5 FFD 关键规则

- `table4.unk` 不能为 0；按 face 众数回填（Chainprinter 204 / Ford 172 / TMP3 109）。
- `advance = table4.scale` 原值，**不除以 2**。
- 汉字 xadvance 必须全角统一；拉丁对齐英文原版实测宽度。
- 图集 RGB 全白，字形只放 alpha；空格字形不能 `w/h = 0`。
- `yoff` = 字形框顶部到墨迹顶部，**不是基线偏移**；基线 = `yoff + h`。

### 5.6 已知不可修

「图标与文字不齐」是**字体设计差异**（原版字母高度有 23~35 分布，思源黑体几乎同高），度量已调到 ±1，停止调优。

---

## 6. 运行时方案（ASI + Hook）

### 6.1 为什么需要

游戏原程序在**拾取弹框**的文本路径上只按**单字节**处理：GOG exe 在 `0x1093B32E`
把任何 **≥0x100 的码点替换成 `0x7F`**，因此该弹框里的宽字符（中文等非 ASCII）不可见。
其它 UI 不受影响，字体数据本身也一直正确。
字体数据本身完全正确（1,432 用字全部覆盖）。

### 6.2 修法

成对 hook：

| 函数 | 方向 |
| --- | --- |
| `0x1093BD90` | 宽字符 → 窄字符 |
| `0x1093BD21` | 窄字符 → 宽字符 |

改用 `CP_UTF8`，CJK 以 UTF-8 往返。3DM exe 用的是同一思路。

### 6.3 工程铁律

| 项 | 规则 |
| --- | --- |
| 定位 | AOB L1 精确特征 → 落空才用 L2；每层必须**恰好 1 命中** |
| hook | 必须用 **naked 转发器**；不能 hook SEH 序言 |
| 分配 | 必须用游戏自己的池（`0x1093BB06` char / `0x1093BB12` wchar） |
| 降级 | 4 个目标缺一 → **整体不装**，游戏退回原样 |
| 安全 | 槽位未就绪不打补丁；未命中打印 PE 指纹 |

源码：`script/asi_probe/`。

---

## 7. PS3 链路与可行性

### 7.1 PS3 与 PC 的异同

| 项 | PS3 欧版试玩 | PC GOG |
| --- | --- | --- |
| 容器 | EPCK / UEF 完全同构 | 同 |
| loc-int 文件 | 31 个（缺 Achievements/Controls/SystemValidation） | 34 个 |
| 键数 | 3,461 | 3,977 |
| 字库 | 178 码点/face，图集 256×512 等 | 同 |
| `Chainprinter_Latin.ffd` | **7,515B XML 依赖清单** | 187B 占位 |

### 7.2 汉化做法

1. 解包 PS3 `loc-int.umd` → 31 个 `.int`。
2. `apply_gog_to_ps3.py` 按「裸键 + 出现次序」回填 GOG 译文，**跳过 Credits**。
3. `rebuild_loc.py build` 重打。
4. 字库直接复用 PC v7.6（1,543 ⊇ 1,432 用字），以 PS3 原版 UI.umd 为底座只换 4 个条目；
   **Chainprinter XML 原样保留**。

产物：`PS3/备用/loc-int.umd`（75,545B `e56a8f56…`）、`UI_PS3_CHS.umd`（37,329,772B `643d0630…`）。

### 7.3 风险与结论

- PS3 引擎是否接受扩容图集**未实机验证**（PC 已验证 4096×2048）。
- 哈萨克语补丁证明：**描述符可加码点而不改图集尺寸**（178→243），是低风险参照；
  但 1,543 个汉字塞不进 256×512/512×1024/256×256，扩容不可避免。
- 补丁**只需换两个数据文件**，EBOOT 不碰、不需要 `make_fself` 重签。
- PKG→ISO 工具链（rap2rif / make_fself / makeps3iso）可脚本化，但本机无 gcc 与密钥，未实跑。

> 完整可行性分析见 `docs/ps3-feasibility.md`（仓库内）。

---

## 8. 关键数值速查

| 项 | 值 |
| --- | --- |
| PC loc-int 键数 / 文件数 | 3,977 / 34 |
| PS3 loc-int 键数 / 文件数 | 3,461 / 31 |
| 英文原版码点 | 178 |
| v7.6 码点数 | 1,543 |
| tmp3 1024² 容量上限 | 1,611 |
| UI.umd 条目（PC / PS3） | 117 / 115 |
| UI.umd 会变的条目 | 4 |
| 8 个尺寸字段 | 见 §5.4 |
| 图集扩容 | ❌ 已否证 |

---

## 9. 禁忌清单

1. ❌ 用 texconv 编码 DXT5 字体图集（alpha 段会被压坏 → 全黑/丢字）。
2. ❌ 按字节 replace 修改 EPCK 文本（内层偏移不更新）。
3. ❌ 扩容图集（引擎对尺寸敏感，已两次实测失败）。
4. ❌ `table4.unk = 0`（FFDConverter 默认行为，必须回填）。
5. ❌ 只改 2 个尺寸字段（必须 8 个）。
6. ❌ 按行位置回填 CSV（Paratranz 行序会变，必须按键名）。
7. ❌ 把 PS3 的 `Chainprinter_Latin.ffd` 当 FFD 描述符（它是 XML）。
8. ❌ 对 PS3/非欧美 `.int` 直接按 `\r\n` split（可能是 LF，先归一化）。
9. ❌ 把 `advance` 除以 2（它就是 `table4.scale` 原值）。
10. ❌ 在游戏本体文件上覆盖修改（用 `update/` 虚拟覆盖）。

---

## 10. 脚本索引

| 脚本 | 职责 |
| --- | --- |
| `loc_pipeline.py` | **统一入口**：export / apply / verify |
| `unpack_umd.py` | `.umd` 解包/信息/文本提取（EPCK+UEF） |
| `pack_epck.py` | EPCK 容器层打包/解包/校验 |
| `pack_uef.py` | UEF 容器层打包/解包/往返校验 |
| `pack_utx.py` | UTX 图集替换（8 字段联动） |
| `rebuild_loc.py` | `.int` ⇄ EPCK `.umd` |
| `int_to_paratranz.py` | `.int` → Paratranz CSV |
| `apply_by_key.py` | CSV → `.int`（按键名 + 次序） |
| `verify_loc_int.py` | 成品逐条对照 CSV |
| `normalize_keys.py` | 重复键加 `#n` 后缀 |
| `check_csv_parity.py` | CHS / ENG 键值与原文一致性 |
| `export_txt.py` | CSV → 可 diff 的纯文本 |
| `analyze_font.py` | FFD / UTX 解析与图集反解 |
| `rebuild_fonts.py` | **字库总控**：TTF → UI.umd |
| `dxt5_encode.py` | 自研 DXT5 编码（只编码 alpha） |
| `check_font_coverage.py` | 缺字 / 冗余字审计 |
| `scan_charset.py` | 译文用字统计 |
| `apply_gog_to_ps3.py` | GOG 译文 → PS3 `.int` |
| `parse_procmon.py` | ProcMon 日志 → 资源加载报告 |
| `asi_probe/` | ASI + MinHook 源码 |

---

## 11. 外部工具与参考

| 工具/项目 | 用途 | 位置 |
| --- | --- | --- |
| snowb-bmf CLI | TTF → BMFont + PNG | `tool/snowb-bmf/` |
| FFDConverter | `.fnt` ⇄ `.ffd` | `tool/FFDConverter/` |
| DirectXTex texconv | 仅作 DDS 检查，**禁止编码字体图集** | `tool/DirectXTex/` |
| unumd (Gildor) | 只解包，不能打包 | `tool/unumd/` |
| `.UMD Unpack` | 解包最准，不能打包 | `tool/.UMD Unpack/` |
| Ultimate ASI Loader | `dinput8.dll` 代理注入 | 随补丁分发 |
| MinHook | inline hook | `tool/asi_hook/` |
| Process Monitor | 运行时文件访问观测 | `tool/ProcessMonitor/` |
| x64dbg | 动态调试 | `tool/x64dbg_gui/` |
| diaphora | 二进制函数比对 | `tool/diaphora/` |

参考开源实现：
- `gmutinel/misc-cpp`（Vash UMD 解包器，EPCK 权威字段布局）
- `jonzlin95/UModel` 分叉（LEAD 读取器，`UnUbisoft.cpp`）
- `SvenGDK/PS-Multi-Tools`（PKG/ISO，纯 GUI）
- `windsurfer1122/flatz-rif-rap-converters`（rap2rif，CLI）
- `cfwprpht/Make_FSELF_GUI`（底层 `make_fself.exe` CLI）
- `bucanero/ps3iso-utils`（`makeps3iso`，CLI）
