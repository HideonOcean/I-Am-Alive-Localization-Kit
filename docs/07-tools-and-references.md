# 07 · 第三方工具、开源参考与帮助来源

> 本仓库只包含自研脚本与源码；下列工具需自行获取，不随仓库分发。
> 每个 GitHub 项目都标注它**具体帮助解决了什么问题**，以及是否实际采用。

---

## 1. 必需工具（本地运行环境）

| 工具 | 用途 | 备注 |
| --- | --- | --- |
| **Python 3.9+** | 运行 `scripts/` | 多数脚本仅用标准库 |
| [`py7zr`](https://pypi.org/project/py7zr/) | 读取 `.7z` 补丁包 | `pip install py7zr` |
| **snowb-bmf** | TTF → BMFont（`.fnt` + PNG） | Node.js；本仓库内置无头 CLI，基于其库 |
| **FFDConverter** | `.fnt` ⇄ `.ffd` | [epilx/FFDConverter](https://github.com/eprilx/FFDConverter) |
| **DirectXTex `texconv`** | 检查 DDS | [microsoft/DirectXTex](https://github.com/microsoft/DirectXTex)；⚠ **禁止**编码字体图集 |
| **MSVC** | 编译 ASI 插件 | `src/asi/build.bat` |
| **MinHook** | inline hook 库 | [TsudaKageyu/minhook](https://github.com/TsudaKageyu/minhook) |
| **Ultimate ASI Loader** | `dinput8.dll` 代理注入 | [ThirteenAG/Ultimate-ASI-Loader](https://github.com/ThirteenAG/Ultimate-ASI-Loader) |

---

## 2. GitHub 项目：帮助点索引

### 2.1 容器格式（EPCK / UEF）

| 项目 | 帮助解决了什么 | 采用方式 |
| --- | --- | --- |
| [gmutinel/misc-cpp](https://github.com/gmutinel/misc-cpp) | EPCK 头部长期被错读成 4 个 u32。其 Vash UMD 解包器源码给出真实布局：`SizeTableStart` 在 `0x0C`，**`0x10` 是 1 字节 `Flags`**，其后才是 `DataSkip` / `TableSizeUncompr` / `TableSizeCompr`。这让页表可读、容器可逐字节重建。 | 作为**字段语义的权威来源**；未直接调用其代码 |
| [jonzlin95/UModel](https://github.com/jonzlin95/UModel) | `UnUbisoft.cpp` 独立佐证同一布局（`BufferSize << FileSize << DirectoryOffset << Flags(byte)`）；同时证明 `SaveUMDArchive` 是死代码。 | 只参考源码；其二进制**解不了**本作容器 |

> 结论：EPCK 的字段表由两份独立源码交叉验证，再用三份实际文件做逐字节重建确认。

### 2.2 字库与纹理

| 项目 | 帮助解决了什么 | 采用方式 |
| --- | --- | --- |
| [epilx/FFDConverter](https://github.com/eprilx/FFDConverter) | 提供 `.fnt` ⇄ `.ffd` 转换；读源码定位到它把 `table4.unk` 硬编码为 0（`FFDFunction.cs`），这是启动闪退的根因。 | 实际使用；外层加 `unk` 回填步骤 |
| [microsoft/DirectXTex](https://github.com/microsoft/DirectXTex) | `texconv` 是最初的 DDS 编码器，也暴露了最大陷阱：BC3/DXT5 的 **alpha 段被压成 255**，字形信息全在 alpha，导致文字模糊/丢字。 | **只用于检查** DDS；编码改为自研 `dxt5_encode.py` |
| **snowb-bmf** | TTF → BMFont 的栅格化与度量（`xadvance` 的来源）。 | 内置无头 CLI `bmf-generate.mjs` |

> 由此形成了两条硬规则：字体图集禁止用 texconv 编码；`.ffd` 生成后必须回填 `table4.unk`。

### 2.3 PC 运行时

| 项目 | 帮助解决了什么 | 采用方式 |
| --- | --- | --- |
| [TsudaKageyu/minhook](https://github.com/TsudaKageyu/minhook) | 提供 inline hook 引擎，用于成对 hook 字符转换函数（`0x1093BD90` / `0x1093BD21`），让 ≥0x100 的码点不再被替换成 `0x7F`。 | 编译进 ASI 插件 |
| [ThirteenAG/Ultimate-ASI-Loader](https://github.com/ThirteenAG/Ultimate-ASI-Loader) | `update/` 虚拟覆盖目录实现零覆盖部署：游戏读到汉化资源，原文件不动。 | 作为 `dinput8.dll` 随补丁分发 |
| [x64dbg/x64dbg](https://github.com/x64dbg/x64dbg) | 动态调试拾取弹框，确认「文本正确、问题在单字符转换」；headless 模式用于脚本化探针。 | 调试工具 |
| [joxeankoret/diaphora](https://github.com/joxeankoret/diaphora) | 对 GOG 与 3DM 两个 exe 做函数级比对，确认差异是**单个调用点**而非大面积补丁。 | 分析工具 |

### 2.4 PS3

| 项目 | 帮助解决了什么 | 采用方式 |
| --- | --- | --- |
| [SvenGDK/PS-Multi-Tools](https://github.com/SvenGDK/PS-Multi-Tools) | 用于 PKG 信息查看与解包；源码核实其入口是 Avalonia **GUI**，只接受单文件参数，**不可脚本化**。 | 图形化一次性操作；不进入自动化链路 |
| [windsurfer1122/flatz-rif-rap-converters](https://github.com/windsurfer1122/flatz-rif-rap-converters) | `rap2rif` / `rap2rifkey`；其中 AES + pbox 变换是「16 字节 RAP → RIF」的参考实现，用于 HEN 授权。 | CLI 可脚本化 |
| [cfwprpht/Make_FSELF_GUI](https://github.com/cfwprpht/Make_FSELF_GUI) | 源码揭示底层调用 `make_fself.exe` 的参数（`--paid` / `--ptype` / `--app-version` / `--fw-version` / `--auth-info`），证明重签可脚本化；据此判断**本项目不需要重签**。 | 只做可行性判断 |
| [bucanero/ps3iso-utils](https://github.com/bucanero/ps3iso-utils) | `makeps3iso [-p0] [-s] <path> <out.iso>`，提供免交互的文件夹→ISO 命令。 | 仅文档化；本机缺 gcc 未实跑 |

> PS3 汉化本身只需替换两个数据文件，**不需要**上述工具；它们用于制作 ISO 或免授权分发。

---

## 3. 评估过但未采用

| 项目 | 未采用原因 |
| --- | --- |
| QuickBMS（aluigi.org） | 通用解包框架擅长「提取」，但 EPCK 要求**逐字节重建**，其脚本模型不适合 |
| XeNTaX 社区脚本 | 提供了线索，但格式细节与实测不符；最终以源码 + 实测为准 |
| UModel 二进制 | 解不了本作的 EPCK/UEF；只有源码有参考价值 |
| unumd（Gildor UmdExtract） | 解包准确（需 `-unpack -noxor`），但**不能打包**；仅作交叉验证 |
| `.UMD Unpack` | 解包最准，同样不能打包 |
| PS-Multi-Tools 的自动化 | GUI-only，无法无人值守 |

---

## 4. 第三方二进制来源

| 工具 | 来源 |
| --- | --- |
| FFDConverter | https://github.com/eprilx/FFDConverter |
| DirectXTex texconv | https://github.com/microsoft/DirectXTex |
| x64dbg | https://github.com/x64dbg/x64dbg |
| diaphora | https://github.com/joxeankoret/diaphora |
| MinHook | https://github.com/TsudaKageyu/minhook |
| Ultimate ASI Loader | https://github.com/ThirteenAG/Ultimate-ASI-Loader |
| unumd | Gildor's UModel tools（gildor.org） |
| snowb-bmf | BMFont 生成器（本地内置） |

---

## 5. 结论

- 每个格式结论都至少有一个**独立来源**（源码、另一工具、或实测文件）交叉验证；
- 工具只解决「可达性」，真正的格式语义以**逐字节重建成功**为准；
- 所有「未实测」的结论在文档中都明确标注。
