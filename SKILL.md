---
name: sci-figure-export-preflight
description: "科研图规范导出与文件预检 Skill：读取 12 字段技术要求 JSON 与提供 make_figure() 的 matplotlib 作图脚本，导出 TIFF/PDF/EPS（物理尺寸、DPI、色彩模式、压缩、字体嵌入或转曲、线宽下限、半透明按白底拼合、文件大小），再对真实文件实测并写 preflight.json 与 result.json。触发词：科研图导出、规范导出、文件预检、preflight、TIFF/PDF/EPS、字体嵌入、文字转曲、线宽检查、颜色模式、透明拼合。"
---

# 科研图规范导出与文件预检（export_artwork.py → preflight.json → result.json）

## When to Use

题目提供：

- 一份**技术要求 JSON**（12 个字段：格式、宽度、最大高度、DPI、颜色模式、压缩、字体、线宽、透明度、文件大小……）
- 一个**作图脚本 `*.py`**（定义 `make_figure()`，返回 `matplotlib.figure.Figure`）

要求交付**按规范导出的图文件** + **基于真实文件实测的 `preflight.json`**（以及平台统一约定的 `result.json`）。

**不适用**：要求重算科研数据、重绘数据图稿（作图脚本已给定）；要求调用外部程序（Ghostscript/Inkscape 等被禁用）；要求伪造/修改 dpi 标签或夸大位图分辨率。

## 一条命令出口（先跑这个）

```bash
# 平台环境：Skill 装在 /skills/weekly-skill，输入在 /input，输出在 /app/output
python3 /skills/weekly-skill/export_artwork.py /input/<要求.json> /input/<作图脚本.py> /app/output
# 可选：复核/刷新 result.json 与契约自检（export_artwork.py 已自动写 result.json）
python3 /skills/weekly-skill/scripts/make_result.py --input /input/<要求.json> --out /app/output
python3 /skills/weekly-skill/scripts/selfcheck.py --out /app/output --req /input/<要求.json>
```

在 Skill 根目录下可直接 `python3 export_artwork.py <要求.json> <作图脚本.py> <输出目录>`。
**评测器会直接查找并运行 Skill 包内的 `export_artwork.py`**（本包根目录），不需要 AI 现写脚本。

每个案例单独一个输出目录（多案例时逐案例运行，互不覆盖）。
正常结束（退出码 0）时，输出目录一定有：

1. `<要求.json 的 file_name>`（如 `Fig2.pdf` / `FigA.tif` / `FigB.eps`）
2. `preflight.json`（对刚写出的文件重新打开实测）
3. `result.json`（平台统一约定结果信封；`export_artwork.py` 直接写出，含 `case_id`/`output_contract` 字段映射、`status`/`all_pass`/`checks`/`limitations`/`sources`）

若输入或执行异常（缺脚本、非法格式、作图脚本报错等），脚本会**尽量写出结构化失败报告**（`preflight.json` 各项 `pass:false`、`result.json` `status=failed` + `error`）并以退出码 4 结束；正常导出但某项检查未过时退出码仍为 0，`all_pass=false`、`result.status=partial`。

## 目录与分工

| 路径 | 作用 |
|---|---|
| `export_artwork.py` | **唯一入口脚本**（自包含，仅依赖 matplotlib / numpy / Pillow / pymupdf）。读要求 → 调 `make_figure()` → 适配尺寸与布局 → 按格式导出 → 重新读取文件实测 → 写 `preflight.json` |
| `scripts/make_result.py` | 基于 `preflight.json` 生成 `result.json`（status / outputs / checks / limitations / sources / uncertainty） |
| `scripts/selfcheck.py` | 交付前闸门：核对导出文件是否存在、`preflight.json` 必填检查项/字段/类型、`all_pass` 自洽、`result.json` 一致 |
| `examples/` | 合成演示脚本与要求 JSON（非评测案例） |
| `templates/result_schema.md` | `result.json` / `preflight.json` 字段速查 |

## 输入要求 JSON（12 字段）

| 字段 | 取值 / 含义 | 导出时的处理 |
|---|---|---|
| `journal` | 期刊名（备注） | 仅记录，不参与计算 |
| `file_name` | 目标文件名（含扩展名） | 输出目录内按此名写出（只取 basename） |
| `format` | `TIFF` / `PDF` / `EPS` | 决定导出路径与实测方式；文件实际格式必须一致且单页 |
| `width_mm` | 目标宽度（mm） | 重设图幅宽度为 `width_mm/25.4` 英寸；实测宽度须在 **±0.5 mm** 内 |
| `max_height_mm` | 高度上限（mm） | 高度按原图纵横比随宽度缩放；超过上限时截到上限（保持宽度） |
| `dpi` | 300–1200 | TIFF：按该 dpi 真实栅格化并写入 dpi 标签；PDF/EPS：保存 dpi，使内嵌位图有效分辨率 ≥ 该值 |
| `color_mode` | `RGB` / `CMYK` / `Grayscale`（仅 TIFF） | 栅格化后转换为对应模式 |
| `compression` | `LZW` / `null`（仅 TIFF） | `LZW` 时用 LZW 压缩；`null` 时不要求，若文件超过大小上限自动改用 LZW |
| `transparency_allowed` | 布尔 | `false`：把半透明颜色/元素按 `c_out = alpha*c + (1-alpha)*1.0` **拼合到白底**，不输出任何 alpha / 软蒙版 |
| `fonts` | `embed` / `outline`（仅 PDF/EPS） | `embed`：嵌入 TrueType（非 Type 3）且文字可提取；`outline`：所有文字转矢量轮廓（无字体资源、无可提取文字） |
| `min_line_width_pt` | 数值（仅 PDF/EPS） | 所有可见描边线宽（坐标轴、刻度、网格、误差棒、图例框、柱边框、等高线、注释箭头、标记描边）提升到 ≥ 该值 |
| `max_file_size_mb` | 上限（1 MB = 1024×1024 B） | 写入后实测；超限时 PDF 做无损结构清理、未要求压缩的 TIFF 改 LZW 重试 |

## 导出与判断规则（脚本内部顺序）

1. **读作图脚本**：`Agg` 后端；`plt.show()` 置空；把脚本所在目录加入 `sys.path`；`make_figure()` 返回 `Figure`（返回 `None` 时取当前图；返回 `Axes` 时取 `.figure`）。
2. **尺寸**：`width_mm` 定宽，`height = width × 原高/原宽`，`max_height_mm` 封顶。
3. **布局**：若文字超出画布，自动 `tight_layout`（pad 逐步收紧）；仍溢出则逐步缩小字号直到全部落在画布内——**避免边缘裁切**。已启用 constrained_layout 的图会先冻结布局再转曲。
4. **透明度**：`transparency_allowed=false` 时遍历所有艺术元素（Patch/Line2D/Collection/Text/Image），把 `alpha` 折进 RGB 并与白底拼合，再把 alpha 置 1。
5. **字体**：`embed` → `pdf.fonttype=42`、`ps.fonttype=42`（TrueType，非 Type 3）；`outline` → 用 `TextPath` 把每个 Text（含刻度、标题、图例、注释、多行、旋转、colorbar、contour 标签）替换成矢量 `PathPatch`，再清空刻度格式化器，确保文件内无字体、无文字对象。
   - 中文字体按 TrueType/TrueType Collection 优先选择（DejaVu → Noto/思源/文泉驿 → SimHei/微软雅黑 等，实际可用者优先），避免 CFF/OTF 字体在 Type 42 嵌入时渲染异常。
6. **线宽**：遍历 `Line2D`（含刻度线、网格）、`Patch`（含柱子、 spines、图例框）、`Collection`（散点、等高线、误差棒线集）、`Annotation.arrow_patch`、`hatch` 线宽，统一 `max(lw, min_line_width_pt)`。
7. **导出**：TIFF 用 matplotlib 以要求 dpi 栅格化后经 Pillow 转换模式/压缩/写 dpi 标签；PDF/EPS 由 matplotlib 矢量后端写出（保持矢量，不栅格化）。
8. **实测（关键）**：重新打开写出的真实文件测量——PDF 用 `pymupdf`（页宽高、字体类型、可提取文字、每条描边线宽、`fill_opacity/stroke_opacity`、图像 smask 与有效 dpi）；EPS 解析 `%%HiResBoundingBox`、`/FontType`、`setlinewidth`、文字操作符；TIFF 用 Pillow（像素尺寸、dpi 标签、mode、compression、alpha）。
9. **写 `preflight.json`**：每项 `{required, measured, pass}` + `all_pass`，**永远以实测为准**；不合格就写 `pass:false` 并在 `result.json` 里如实写 `status=partial` 与 `limitations`，不改数、不伪造。

## `preflight.json` 契约（必填键名）

```json
{
  "file": "Fig2.pdf",
  "checks": {
    "format":            {"required": "PDF",   "measured": "PDF",      "pass": true},
    "width_mm":          {"required": 89,      "measured": 89.0,       "pass": true},
    "height_mm":         {"required": "<= 240","measured": 66.75,      "pass": true},
    "fonts":             {"required": "embed", "measured": "TrueType", "pass": true},
    "min_line_width_pt": {"required": ">= 0.5","measured": 0.5,        "pass": true},
    "transparency":      {"required": "none",  "measured": "none",     "pass": true},
    "file_size_mb":      {"required": "<= 5",  "measured": 0.019,      "pass": true}
  },
  "all_pass": true
}
```

- 所有格式必含：`format`、`width_mm`、`height_mm`、`file_size_mb`
- TIFF 必含：`dpi`、`color_mode`；`compression=="LZW"` 时加 `compression`
- PDF/EPS 必含：`fonts`、`min_line_width_pt`；**内嵌位图时加 `dpi`**（位图有效分辨率）
- `transparency_allowed == false` 时必含：`transparency`
- 单位：`width_mm`/`height_mm` 毫米；`dpi` dpi 数值；`min_line_width_pt` pt 数值；`file_size_mb` MB 数值；`color_mode` 为 `"RGB"`/`"CMYK"`/`"Grayscale"`。
- `all_pass` 必须等于所有 `pass` 的与。

## `result.json`（`export_artwork.py` 自动写出；`scripts/make_result.py` 可刷新）

- **case / 契约发现**：自动在要求文件目录、作图脚本目录、`cwd`、`/input` 查找 `case.json`（也接受要求 JSON 内嵌的 `case_id`/`output_contract`），读取 `case_id` 与 `output_contract`（支持 `list[str]`、`list[dict]`、`dict`、JSON-Schema `properties` 等形态），逐字段映射到真实产物/检查结果（无法映射的置 `null` 并记入 `_contract.missing` 与 `uncertainty`）。
- 顶层字段：`case_id`、`status`（`success`/`partial`/`failed`）、`success`、`all_pass`、`file`/`file_name`、`format`、`preflight_file`、`preflight`（完整报告）、`checks`、`metrics`、`required`、`passes`、`failures`、`limitations`、`uncertainty`、`artifacts`、`outputs`/`files`、`sources`、`requirement`、`summary`、`environment`、`generated_at`、`generator`，以及契约字段与 `_contract`。
- `status=success` 当且仅当导出文件存在且 `all_pass=true`；否则 `partial`（有文件但有检查未过）或 `failed`（异常/无文件），并把未通过项写进 `limitations`。

## 异常处理

| 情况 | 行为 |
|---|---|
| 要求 JSON 缺字段 / 别名 / 嵌套 / 单位 | 缺省值（宽 89、最大高 240、dpi 300、color_mode RGB、transparency false、max_size 10 MB）；支持常见别名（如 `resolution_dpi`、`colour_mode`、`max_size_mb`）、嵌套（`dimensions`、`export` 等）与单位后缀（`_cm`/`_in`/`_px`）；`format` 缺失时按 `file_name` 扩展名推断 |
| 不支持的 format | 退出码 4，`ERROR: ValueError: unsupported format`，写 failed 报告，不伪造文件 |
| 作图脚本不存在 / 缺 `make_figure()` / 作图报错 | 退出码 4，`ERROR: ...` 一行明确报错，写 `result.json(status=failed)` 与失败 `preflight.json` |
| 图内文字超界或互相重叠（窄栏长标签/密集标注） | `tight_layout` → 必要时缩字号，优先保证不裁边、不重叠；仍不行才继续 |
| 文件超过大小上限 | PDF：`fitz` 无损清理（garbage=4, deflate）；TIFF 未要求压缩时改 LZW；仍超则 `pass:false` 如实记 |
| 某项指标未达标 | 照实写 `pass:false` / `all_pass:false` / `result.status=partial` + `limitations`，**不修改测量值** |
| 无法完成的检查 | 写入 `limitations`/`uncertainty`，不宣称已做未做的验证（例如不声称"已在外部软件中验证兼容"） |

## 能力边界（明确不做）

- 不调用 Ghostscript / Inkscape / LaTeX 等外部程序；不联网；只用预装 `matplotlib`、`numpy`、`Pillow`、`pymupdf`、`pypdf`。
- `PDF/EPS 内嵌位图有效 dpi` 按文件里的真实像素/显示尺寸测量；不修改 dpi 标签，不把插值放大说成"恢复原生细节"。
- 只从已给定的作图脚本出发，不重新设计图稿或科研内容。
- 单案例 120 秒限制内完成（本地实测 1.3–6 秒/案例）。

## 自检

```bash
python3 scripts/selfcheck.py --out /app/output --req /input/<要求.json>
```

`PASS` 表示契约齐全（文件存在、必填检查键齐全、类型正确、`all_pass` 自洽、`result.json` 一致）；有未过检查时会 `WARN` 但不算契约失败。示例见 `examples/README.md`。
