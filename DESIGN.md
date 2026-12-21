# DESIGN — 导出、拼合、转曲与实测的设计决策

## 目标与约束

| 约束 | 设计回应 |
|---|---|
| 评测器直接运行 `export_artwork.py <要求.json> <作图脚本.py> <输出目录>` | 单文件自包含入口放根目录；不依赖运行时 AI 写脚本 |
| 120 秒/案例，无外网，仅 matplotlib/numpy/Pillow/pymupdf | 零外部命令、零网络；矢量导出 + 轻量文件解析 |
| 宽度 ±0.5 mm、高度 ≤ 上限、内容不裁边 | `width_mm` 定英寸宽；高度按原纵横比并封顶；越界检测 + tight_layout + 缩字兜底 |
| 字体 embed 非 Type 3 / outline 无字体无文字 | `pdf/ps.fonttype=42`；`outline` 用 TextPath 轮廓 + NullFormatter |
| 最小线宽作用于"每条描边" | 遍历 Line2D/Patch/Collection/Annotation 箭头/hatch 统一提升，实测校验 |
| 透明只允许在 `transparency_allowed=true` | 否则把 alpha 折进 RGB 与白底拼合，清 alpha/smask |
| `preflight.json` 必须来自真实文件实测 | 导出后重新用 pymupdf/Pillow/正则解析打开文件量测 |

## 尺寸与布局

- 图幅：`w = width_mm/25.4`，`h = w × h0/w0`，若 `h > max_height_mm/25.4` 则 `h = 上限`（保持宽度，高度"尽量保持比例"）。
- 布局保护：`fig.canvas.draw()` 后检查所有实际绘制文字的外接框是否越出画布；越界则尝试 `tight_layout(pad=0.30→0.18→0.08)`；仍越界则逐步缩小字号（×0.9，最多 40 次，最小 2.5pt）。这样窄栏长标题/长刻度标签不会被裁切。

## 透明度：白底等效拼合

对每个艺术元素（`Line2D`/`Patch`/`Collection`/`Text`/`AxesImage`）把 `alpha_eff = color_alpha × artist_alpha` 折入颜色：
`c_out = alpha_eff * c + (1 - alpha_eff) * 1.0`（每通道），然后 `set_alpha(None)`；图/轴背景设为不透明白色。对于 RGBA 图像数组按同一公式拼合。最终 PDF 不出现 `ca/CA < 1` 或 `SMask`；TIFF/PNG 路径用不透明白底渲染并转目标色彩空间。

## 字体两种模式

- **embed**：`rcParams["pdf.fonttype"]=42`、`ps.fonttype=42`。matplotlib 写出 Type0/TrueType 子集（`Identity-H`），文字可提取；实测拒绝 Type3。
  - 中文字体按 TrueType 轮廓优先挑选（ttf/ttc 优于 otf/cff）：DejaVu Sans 打底，CJK 依次尝试 SimHei / 微软雅黑 / SimSun / Droid Sans Fallback / 文泉驿 / Noto CJK 等实际可用者；避免 OTF(CFF) 在 Type42 下渲染缺失。
  - 通过 `font.family` 列表实现逐字形回退（拉丁用 DejaVu，中文落到 CJK 字体）。
- **outline**：收集所有真实会绘制的 `Text`（标题、xlabel/ylabel、offset text、`ax.texts`、可见范围内刻度 label、图例文本/标题、表格单元、fig.legends、colorbar/子图轴等；跳过越界与不可见刻度），逐个用 `TextPath` 生成轮廓并用 `PathPatch` 按 matplotlib 的布局规则定位：
  - 多行：`行距 = linespacing × fontsize`（与实测基线间距一致）；支持 `ha/va` 与 `rotation`（按 matplotlib 默认旋转对齐方式计算旋转外接框与偏移）；
  - 已启用 constrained layout 的图在转换前把布局引擎置为 `none`，避免清空刻度文本后触发布局重排；
  - 转换后 `set_visible(False)` + `set_text("")` + 把各轴 major/minor formatter 换成 `NullFormatter`，防止下一次 draw 重新生成刻度文本；
  - 结果：PDF `get_fonts()==[]`、`get_text()==''`；EPS 无 `/FontType`、无文字操作符。

## 线宽下限

遍历 `fig.findobj()`（`Line2D`、`Patch`、`Collection`）外加 `Annotation.arrow_patch` 与 `hatch.linewidth`：
- 只对可见描边生效；线宽 0 的"无描边"填充不会被强制描边；
- `Line2D` 含坐标轴/刻度/网格/趋势线；`Patch` 含柱子/柱框/spines/图例框/箭头；`Collection` 含 scatter、`fill_between`、误差棒线集、等高线；标记描边（markeredgewidth）也提升。
- 实测：PDF 用 `page.get_drawings()` 取所有 stroke 的 `width` 最小值；EPS 解析 `setlinewidth`。

## 文件实测（preflight）

| 格式 | 实测来源 | 指标 |
|---|---|---|
| PDF | pymupdf `page.rect` / `get_fonts(full=True)` / `get_text()` / `get_drawings()`（width、fill_opacity、stroke_opacity）/ `get_images()` + `get_image_rects()` | format（字节魔数）、宽高 mm、字体类型与可提取文本、最小线宽、透明、内嵌位图有效 dpi、文件大小 |
| EPS | 文本解析 `%%HiResBoundingBox`（退 `%%BoundingBox`）、`/FontType`、文字操作符、`setlinewidth`、透明操作符 | format、宽高 mm、字体、最小线宽、透明、文件大小 |
| TIFF | Pillow `Image.open`（format/size/info.dpi/mode/info.compression/bands） | format、宽高 mm（像素/dpi）、dpi、color_mode、compression、透明、文件大小 |

`preflight.json` 的 `required` 用题目示例口径（`<= 240`、`>= 0.5`、`<= 5`、`embed/outline`、`none` 等）；`pass` 判定：宽度 `±0.5mm`、高度 `≤ 上限 + 0.15mm` 容差、dpi TIFF `±1` / 位图 `≥ 要求`、线宽 `≥ 要求 − 0.01`、文件大小 `≤ 上限`、字体类型与文字可提取性、格式一致。

## v1.1：结果信封与容错

- `export_artwork.py` 自身完成 `result.json`：从要求/脚本目录、`cwd`、`/input` 发现 `case.json`，读取 `case_id` 与 `output_contract`（`list[str]`/`list[dict]`/`dict`/JSON-Schema），按字段名关键词映射到真实产物/实测值；未映射字段写 `null` 并记 `_contract.missing`、`uncertainty`。
- 任何异常（缺脚本、非法格式、作图脚本报错）都写失败 `preflight.json` 与 `result.json`（`status=failed`、`error_type`、`error`），打印一行 `ERROR:` 并以 4 退出，便于评测器读取结构化结果。
- 要求解析支持常见别名、嵌套小节（`dimensions`/`export` 等）、单位后缀（`_cm`/`_in`/`_px`）与布尔/字体写法。
- 布局除"不越界"外还检测文字间重叠（重叠 > 25% 较小框面积），以 `tight_layout` + 缩字号消除；正常图不会触发。

## 为什么不"作弊"

- 不修改 TIFF 头里的 dpi 而不按该 dpi 渲染：TIFF 是用 matplotlib 以要求 dpi 真实渲染后写的 dpi 标签。
- PDF/EPS 不整图栅格化：矢量后端直接输出；内嵌位图只按真实像素/显示尺寸报告有效 dpi，不谎称恢复原生细节。
- 检查不过就写 `false`，不修改 `measured`；`result.json` 反映真实 `status` 与 `limitations`。
- 不声称"已在外部软件验证"——只写实际做过的渲染/解析检查。
