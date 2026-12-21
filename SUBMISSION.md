# SUBMISSION — 科研图规范导出与文件检查（S06）

## 好任务

面向「规范导出与文件检查」任务：期刊/会议对科研图稿有硬性交付规范（TIFF/PDF/EPS、物理宽度、最大高度、DPI、颜色模式、压缩方式、字体嵌入或全部转曲、最小线宽、是否允许透明、文件大小）。研究者本地预览正常，导出后常出现尺寸偏差、文字被裁、字体变 Type 3、半透明变灰块、线宽过细、超文件大小等问题。

本 Skill 的典型输入：一份 12 字段的技术要求 JSON + 一个提供 `make_figure()` 的 matplotlib 作图脚本；典型产出：符合要求的图文件 + 基于真实文件重新读取量测的 `preflight.json`（另附 `result.json`）。

明确不处理：重新做数据分析或重绘内容；调用外部软件；伪造 dpi/分辨率；没有作图脚本时凭空生成图。
值得做：把"读规范 → 导出 → 逐项实测 → 如实报告"做成确定性脚本，避免 AI 每次手写导出细节与心算指标，也避免"自称通过"的假报告。

## 好作品

- **入口**：`export_artwork.py`（根目录，自包含，`python -X utf8 export_artwork.py <要求.json> <作图脚本.py> <输出目录>`），评测器直接调用；一次运行即产出图文件、`preflight.json` 与平台约定 `result.json`（自动发现 `case.json` 的 `case_id` / `output_contract` 并逐字段映射；异常时写结构化 failed 报告并以 4 退出）；`scripts/make_result.py` 可刷新 `result.json`，`scripts/selfcheck.py` 做交付前契约闸门；`examples/` 为合成演示；`templates/result_schema.md` 为字段速查。
- **分工**：`export_artwork.py` 负责加载作图脚本、设定尺寸/纵横比与布局、透明度白底拼合、字体嵌入或转曲、逐条描边线宽下限、按格式导出；实测器再次打开文件逐项量测并输出 `preflight.json`；`make_result.py`/`selfcheck.py` 负责平台约定与自洽检查。
- **关键判断**：尺寸按 `width_mm` ±0.5mm（height 按原纵横比、`max_height_mm` 封顶）；越界文字先 `tight_layout`、再缩字号防裁切；`transparency_allowed=false` 按 `alpha*c+(1-alpha)` 拼白底并清除 alpha/smask；`fonts=embed` 用 TrueType（`pdf/ps.fonttype=42`，非 Type 3，文字可提取），`outline` 用 `TextPath` 将所有文本（含刻度/图例/注释/多行/旋转/colorbar/contour）转为矢量路径并清空格式化器；`min_line_width_pt` 提升所有可见描边（轴、刻度、网格、误差棒、图例框、柱框、等高线、箭头、标记边）；TIFF 按 dpi 真实栅格化并写 dpi 标签、可转 RGB/CMYK/Grayscale、按需 LZW。
- **可复用/可移植**：仅依赖预装库（matplotlib/numpy/Pillow/pymupdf），不联网、不调用外部程序；只吃"要求 JSON + make_figure() 脚本"两个输入，任意新图稿/新要求直接换参数复用；输出路径、文件名、检查键名均按题目契约固定。

## 好效果

以下均为本机真实运行结果（Windows / Python 3.13 / matplotlib 3.11.2 / Pillow 13.0.0 / pymupdf 2.3），只写做过的验证：

- **合成演示（`examples/`）**：PDF 嵌入、PDF 转曲、TIFF(LZW) 三份要求均 `preflight.all_pass=true`，`selfcheck PASS`，耗时 1.3–2.9 秒/案例。
- **回归矩阵**：9 个自写图稿（折线/柱+误差棒+箭头、imshow+colorbar、中文标签、2×2 子图 constrained_layout、等高线+clabel、旋转刻度+多行标题+注释、半透明图层、极窄长标题） × 6 种要求（PDF embed / PDF outline / EPS embed / EPS outline / TIFF LZW / TIFF 无压缩）= **54 次运行，全部 `all_pass=true`**，0 失败（约 160 秒）。
- **专项核验**：`transparency_allowed=false` 后 PDF `fill_opacity/stroke_opacity` 全部为 1、无 smask，视觉与白底拼合一致；`min_line_width_pt=0.5` 修复了 0.2/0.25/0.3 pt 的细线（网格、误差棒、柱框、注释箭头），实测最小线宽 0.5；`fonts=outline` 的 PDF/EPS 均为 0 字体、0 可提取文字，渲染与嵌入版对照位置一致（含多行、旋转、colorbar 标签）；中文标签在 PDF 中由 TrueType 中文字体嵌入并可提取，outline 版正常显示；TIFF 实测宽度 88.98/119.97 mm、dpi 300.0/600.0、模式 RGB/CMYK/Grayscale、LZW 标签正确；高度封顶（宽 89、上限 40mm）后无裁切；`width_mm` 从 89 到 120、dpi 300 到 600 均通过。
- **负测试**：缺作图脚本 → 退出码 4 + 一行 `ERROR: FileNotFoundError` + 输出目录留下 failed `preflight.json`/`result.json`；非法格式 `JPG` → 同样 failed 报告；`max_file_size_mb=0.0001` → `preflight` 如实 `file_size_mb pass=false`、`result.status=partial`、`limitations` 记录未通过项；篡改/删除 `preflight` 必填键 → `selfcheck FAIL`。
- **结果信封与契约**：直接运行即写 `result.json`（含 `case_id`、`status/success/all_pass`、完整 `checks`、`limitations/uncertainty`、`artifacts/outputs`、`sources`）；`case.json` 的 `output_contract`（`list[str]` 及 JSON-Schema 形态）逐字段映射（13 字段测试映射 12/13，唯一编造字段置 null 并记 `_contract.missing`）；要求 JSON 的嵌套/别名/单位（`width_cm`、`resolution_dpi`、`fonts="embedded"`）也可解析。
- **已知限制**：EPS 的嵌入字体采用 matplotlib 的 Type 42 子集 + `glyphshow`，第三方"EPS 抽取纯文本"能力取决于其 PostScript 解释器；PDF/EPS 内嵌位图的有效 dpi 由真实像素与显示尺寸计算，插值放大的位图不会因此获得原生细节，报告只写实测值；`font=outline` 会把文字渲染为轮廓，不再可编辑/可检索，这是该模式的既定语义。
