# sci-figure-export-preflight

科研图**规范导出 + 实测预检** Skill：给一份技术要求 JSON 和一个 `make_figure()` 作图脚本，产出一份符合规范（TIFF / PDF / EPS）的图文件 + 基于真实文件量测的 `preflight.json`。

## 快速开始

```bash
python3 export_artwork.py examples/demo_requirement_pdf.json examples/demo_fig.py out_demo
# 可选：复核/刷新 result.json（export_artwork.py 已自动写出）与契约自检
python3 scripts/make_result.py --input examples/demo_requirement_pdf.json --out out_demo
python3 scripts/selfcheck.py --out out_demo --req examples/demo_requirement_pdf.json
```

输出目录会得到：`demo_figure.pdf`、`preflight.json`、`result.json`。若同目录/`/input` 有 `case.json`，`result.json` 会带 `case_id` 并填充其 `output_contract` 字段。

## 它做什么

1. 读取 12 字段要求 JSON（格式、宽度 mm、最大高度 mm、dpi、颜色模式、压缩、是否允许透明、字体 embed/outline、最小线宽 pt、最大文件大小 MB、文件名、期刊）。
2. 调作图脚本 `make_figure()` 拿到 `matplotlib` Figure，把图幅缩放到目标宽度（保持纵横比、高度封顶），必要时自动收紧布局/缩字防裁切。
3. 按格式与规范导出：
   - **TIFF**：按 dpi 真实栅格化；RGB/CMYK/Grayscale；LZW（要求时）；写 dpi 标签；
   - **PDF / EPS**：保持矢量；`fonts=embed` 嵌 TrueType（非 Type 3，可提取文字）；`fonts=outline` 将全部文字转为矢量轮廓（无字体、无文字对象）；每条描边线宽 ≥ `min_line_width_pt`；
   - **透明**：`transparency_allowed=false` 时所有半透明颜色按 `alpha*c+(1-alpha)` 与白底拼合并移除 alpha/smask。
4. **重新打开刚写出的文件**实测（pymupdf / Pillow / EPS 解析），写 `preflight.json`（`required/measured/pass/all_pass`）。
5. 直接写平台约定 `result.json`（`make_result.py` 可刷新）；`selfcheck.py` 检查契约齐全与自洽。异常时也尽量留下结构化失败报告。

## 文件

| 文件 | 说明 |
|---|---|
| `SKILL.md` | Skill 说明（给 Agent 的执行手册 + 评测契约速查） |
| `SUBMISSION.md` | 好任务 / 好作品 / 好效果 |
| `export_artwork.py` | 唯一入口：导出 + 实测 + preflight.json |
| `scripts/make_result.py` | 生成 `result.json` |
| `scripts/selfcheck.py` | 契约自检闸门 |
| `examples/` | 合成演示图与 3 类要求 JSON（非评测案例） |
| `templates/result_schema.md` | 输出字段速查 |
| `DESIGN.md` | 设计决策、测量方法与边界 |
| `VERIFICATION.md` | 本地验证矩阵与实测结果 |
| `CHANGELOG.md` | 版本记录 |

## 依赖与限制

- 仅使用预装 `matplotlib`、`numpy`、`Pillow`、`pymupdf`；不调用 Ghostscript / Inkscape / LaTeX，不联网。
- 单案例限时 120 秒；本地实测每案例 1.3–6 秒。
- 详见 `SKILL.md` 的"能力边界"与 `DESIGN.md`。
