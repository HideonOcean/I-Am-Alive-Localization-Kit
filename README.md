# I Am Alive — Localization Toolkit

> Reverse-engineering notes and a reusable toolchain for localizing **I Am Alive**
> (Ubisoft, LEAD Engine) on **PC (GOG)** and **PlayStation 3**.
>
> 中文版：[README.zh-CN.md](README.zh-CN.md)

This repository is **not** a downloadable patch and ships **no game assets**.
It documents *how* the `.umd` containers, the bitmap font system and the runtime
encoding path work, and provides the Python tools that were used to:

1. unpack / repack the `EPCK` and `UEF` containers;
2. export the game text to a translator-friendly CSV and write it back **by key**;
3. rebuild the bitmap font atlas (`UTX` + `FFD` descriptors) from a TTF;
4. patch the executable's UTF-16/UTF-8 conversion at runtime (ASI + MinHook);
5. port the workflow to the PS3 build.

The whole project is a case study of a *feasible general pipeline* for localizing
games built on Ubisoft's LEAD Engine: **unpack → translate → re-font → repack →
verify**, with every format documented at byte level.

---

## Why this is interesting

| Problem | What we found |
| --- | --- |
| `loc-*.umd` is not a ZIP | It is an **EPCK** container: zlib pages + a variable-length `FCompactIndex` page table + an inner file table. Fully byte-reproducible. |
| `UI.umd` is not a ZIP | It is a **UEF** container (Scaleform/Flash resources) with the directory **at the end of the file**. Fully byte-reproducible. |
| Wide characters vanish **in the pickup popup** | This is not a "Chinese" problem. The original executable's pickup-text path handles **single-byte characters only**: code points **≥ 0x100** are replaced with `0x7F`, so CJK — or any other non-ASCII character — disappears **in that popup alone**. Every other UI renders CJK correctly, and the font data was always correct. |
| Font atlas resizing crashes | The engine is sensitive to **atlas dimensions**, not just the size fields. Growing the atlas is not viable — shrink the character set instead. |
| Editing text by byte replacement breaks the archive | The inner file table stores offsets; always rebuild through the tool. |

See [docs/05-ps3-localization.md](docs/05-ps3-localization.md) for the PS3
feasibility analysis and [docs/06-bugs.zh-CN.md](docs/06-bugs.zh-CN.md) for the
full defect log (Chinese).

---

## Repository layout

```
docs/                          Analysis documents (mostly Chinese, byte-level tables)
  00-work-pipeline.zh-CN.md    Condensed work pipeline / rules / key constants
  01-umd-containers.md         EPCK & UEF format specification + tool usage
  02-text-pipeline.md          CSV ⇄ .int ⇄ .umd workflow
  03-font-pipeline.md          TTF → BMFont → DDS/UTX → FFD → UI.umd
  04-pc-runtime-hook.md        ASI + MinHook UTF-8 bridge
  05-ps3-localization.md       PS3 build analysis & feasibility
  06-bugs.zh-CN.md             Defect log (symptom / root cause / fix)
  07-tools-and-references.md   Third-party tools and open-source references
scripts/                       Python toolchain (see below)
src/asi/                       C source of the runtime patch (MinHook)
examples/                      Sanitized sample of the CSV format
```

## Toolchain

| Script | Purpose |
| --- | --- |
| `loc_pipeline.py` | **Single entry point**: `export` / `apply` / `verify` |
| `unpack_umd.py` | `.umd` info / unpack / text extraction (EPCK + UEF) |
| `pack_epck.py` | EPCK container pack / unpack / verify |
| `pack_uef.py` | UEF container pack / extract / roundtrip |
| `pack_utx.py` | Texture-atlas replacement (keeps 8 size fields in sync) |
| `rebuild_loc.py` | `.int` ⇄ EPCK `.umd` (`dump` / `build` / `roundtrip`) |
| `int_to_paratranz.py` | `.int` → 3-column Paratranz CSV |
| `apply_by_key.py` | CSV → `.int` by *key + occurrence* (order-independent) |
| `verify_loc_int.py` | Verify the shipped `.umd` against the CSV |
| `normalize_keys.py` | Disambiguate duplicate keys with `#<n>` |
| `check_csv_parity.py` | CHS vs ENG key/source consistency |
| `export_txt.py` | CSV → diff-friendly plain text |
| `analyze_font.py` | Parse `.ffd` / font `.utx` descriptors and atlases |
| `rebuild_fonts.py` | Font build orchestrator: TTF → `UI.umd` |
| `dxt5_encode.py` | Self-contained DXT5 encoder (alpha-only) |
| `check_font_coverage.py` | Missing / redundant glyph audit |
| `scan_charset.py` | Character inventory from translations |
| `apply_gog_to_ps3.py` | Backfill GOG translations into the PS3 build |
| `parse_procmon.py` | Process Monitor log → resource-access report |

Typical usage:

```bash
# Text
python scripts/loc_pipeline.py export
python scripts/loc_pipeline.py apply
python scripts/loc_pipeline.py verify

# Font
python scripts/rebuild_fonts.py

# Container sanity
python scripts/pack_uef.py roundtrip path/to/UI.umd
python scripts/rebuild_loc.py roundtrip path/to/loc-int.umd
```

Requirements: Python 3.9+ (standard library only for most tools),
[`py7zr`](https://pypi.org/project/py7zr/) for `.7z` inputs.
The font build additionally needs the external tools listed in
[docs/07-tools-and-references.md](docs/07-tools-and-references.md).

## Format overview

**EPCK** (`loc-*.umd`)

```
0x00 "EPCK"
0x04 u32 page size (131072)     0x08 u32 unpacked size
0x0C u32 size-table offset      0x10 u8  flags (0x81 = table | zlib)
0x11 u32 table byte length      0x15 u32 table unpacked size
0x19 u32 table compressed size  0x1D page count / first FCompactIndex
     page table: [n][ (compressed_size, flag) ]  ← variable-length integers
     data: n concatenated zlib streams
```

**UEF** (`UI.umd`)

```
0x00..0x9844  header (name/index tables)
              data area, entries addressed by absolute file offset
              trailing directory at EOF: [off][size][0][name_len][name]
              trailing footer: magic a3c5e39f | f1 | total | 1 | id
```

**FFD** (font descriptor): `table4 = count × [u8 unknown][u8 xadvance_scale]`.
The `unknown` byte **must not be 0** — copy it from a working descriptor.

More detail in [docs/01-umd-containers.md](docs/01-umd-containers.md).

## Open-source credits — and exactly what each project helped solve

This project would not exist without the following open-source work.
Each row names the **concrete problem** the project helped with, not just "used".

| Project | What it helped solve |
| --- | --- |
| [gmutinel/misc-cpp](https://github.com/gmutinel/misc-cpp) | The EPCK header had been misparsed for a long time. Its Vash UMD unpacker showed the real field order — `Flags` is a **byte** at `0x10`, not a u32 — which made the page table readable and the container byte-reproducible. |
| [jonzlin95/UModel](https://github.com/jonzlin95/UModel) | `UnUbisoft.cpp` independently confirmed the same EPCK layout, and showed that `SaveUMDArchive` is dead code. That stopped us from relying on the UModel binary and pushed us to write our own packer. |
| [epilx/FFDConverter](https://github.com/eprilx/FFDConverter) | `.fnt` ⇄ `.ffd` conversion. Reading its source revealed that it hard-codes `table4.unk = 0` — the cause of a launch crash. We kept the converter and added a post-pass that restores the byte from a working sample. |
| [microsoft/DirectXTex](https://github.com/microsoft/DirectXTex) | `texconv` was our first DDS encoder. It exposed the project's biggest trap: BC3/DXT5 **alpha was flattened to 255**, erasing every glyph. It is now used only to inspect DDS files; fonts are encoded by our own `dxt5_encode.py`. |
| [TsudaKageyu/minhook](https://github.com/TsudaKageyu/minhook) | The inline-hook engine behind the ASI patch that fixes code points **≥ 0x100 being replaced by 0x7F** in the pickup popup. |
| [ThirteenAG/Ultimate-ASI-Loader](https://github.com/ThirteenAG/Ultimate-ASI-Loader) | Its `update/` virtual-override directory made **zero-overwrite** deployment possible: the game reads the patched `UI.umd` / `loc-int.umd` while the originals stay untouched. |
| [SvenGDK/PS-Multi-Tools](https://github.com/SvenGDK/PS-Multi-Tools) | Used to inspect and extract the PS3 PKG. Source review showed it is **GUI-only with no scripting entry point**, which is why the PS3 pipeline uses lower-level CLIs instead. |
| [windsurfer1122/flatz-rif-rap-converters](https://github.com/windsurfer1122/flatz-rif-rap-converters) | `rap2rif` / `rap2rifkey`; its AES + pbox conversion was the reference for turning the 16-byte RAP into a RIF usable by HEN. |
| [cfwprpht/Make_FSELF_GUI](https://github.com/cfwprpht/Make_FSELF_GUI) | Its source exposed the `make_fself` CLI parameters, proving EBOOT re-signing could be scripted. We used that finding to decide **not** to re-sign (the patch only swaps data files). |
| [bucanero/ps3iso-utils](https://github.com/bucanero/ps3iso-utils) | `makeps3iso` provided the non-interactive folder→ISO command (`-p0`, `-s`) for the PS3 packaging path. |
| [joxeankoret/diaphora](https://github.com/joxeankoret/diaphora) | Function-level diffing of the GOG and 3DM executables; it helped show the localization difference was a **single call-site change**, not a broad patch. |
| [x64dbg/x64dbg](https://github.com/x64dbg/x64dbg) | Debugging and confirming the character-conversion call chain behind the missing wide characters **in the pickup popup**. |
| **snowb-bmf** | TTF → BMFont rasterization and metrics; the bundled headless CLI is built on its libraries. |
| **unumd** (Gildor UmdExtract) | A second, independent unpacker used to cross-check our EPCK parser. It can unpack but not repack. |

We also evaluated QuickBMS and the XeNTaX community scripts; they did not fit
because EPCK required exact byte-level rebuild rather than extraction.
Details, including what did **not** work, are in
[docs/07-tools-and-references.md](docs/07-tools-and-references.md).

## Scope, legal and credits

- No game files, no extracted script, no font binaries are included.
  `examples/` only shows the CSV *shape* with invented strings.
- The code is released under the [MIT License](LICENSE).
- Game names, trademarks and original assets belong to their respective owners.
  This is an unofficial, non-commercial research project.
- Format knowledge was cross-checked against open-source implementations
  (`gmutinel/misc-cpp`, `jonzlin95/UModel`, `bucanero/ps3iso-utils`, …);
  see [docs/07-tools-and-references.md](docs/07-tools-and-references.md).

## Status

- PC: text, font and runtime patch verified on a real machine.
- PS3: containers parsed, font rebuilt, package applied locally;
  **expanded atlas is not hardware-verified** — read
  [docs/05-ps3-localization.md](docs/05-ps3-localization.md) before using it.
