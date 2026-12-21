# CHANGELOG

## v1.1（2026-12-21）

- `export_artwork.py` **直接写 `result.json`**（不再依赖另跑脚本）：平台统一结果信封，含 `case_id`、`output_contract` 字段映射（`list[str]`/`list[dict]`/`dict`/JSON-Schema 形态）、`status`/`success`/`all_pass`/`checks`/`limitations`/`artifacts`/`outputs`/`sources`/`uncertainty`/`environment` 等；自动在要求/脚本目录、cwd、`/input` 查找 `case.json`。
- 异常兜底：缺脚本/非法格式/作图报错 → 写失败 `preflight.json`（各项 `pass:false`）与 `result.json(status=failed, error)`，一行 `ERROR:`，退出码 4（不吐大段 traceback）。
- 要求解析增强：别名、嵌套小节（`dimensions`/`export` 等）、单位后缀（`_cm`/`_in`/`_px`）、布尔/字体写法归一。
- 布局兜底增强：文字互相重叠检测（>25% 小框面积）→ `tight_layout`/缩字号直至不重叠不裁切。
- `scripts/make_result.py` 复用核心组装逻辑；`scripts/selfcheck.py` 继续做契约闸门。

## v1.0（2026-12-21）

- `export_artwork.py`：单个自包含入口（读 12 字段要求 → `make_figure()` → 尺寸/布局适配 → 透明度白底拼合 → 字体嵌入或 TextPath 转曲 → 全描边线宽下限 → TIFF/PDF/EPS 导出 → 重新打开文件实测 → `preflight.json`）。
- 自适应尺寸：宽度目标 ±0.5mm、纵横比保持、`max_height_mm` 封顶；文字越界时 `tight_layout` → 缩字号兜底防裁切。
- 透明度：`transparency_allowed=false` 时按 `c_out=alpha*c+(1-alpha)` 拼白底，清除 alpha/smask；支持 Patch/Line2D/Collection/Text/AxesImage。
- 字体：`embed` 用 TrueType（非 Type 3，可提取文字），CJK 字体 TrueType 优先+逐字形回退；`outline` 支持多行、旋转、ha/va、图例、colorbar、contour 标签、constrained_layout（冻结布局防重排），文件内无字体/无文字。
- 线宽：Line2D（轴/刻度/网格）/Patch（柱/框/spines/箭头）/Collection（scatter/fill_between/误差棒/等高线）/Annotation 箭头/hatch 统一提升到 `min_line_width_pt`。
- 文件实测：PDF 用 pymupdf（页框、字体、文字、描边宽、opacity、图像 smask 与有效 dpi）；EPS 解析边界框/字体/线宽/文字/透明；TIFF 用 Pillow（dpi 标签、mode、compression、alpha、像素尺寸）。
- `scripts/make_result.py`：由真实 `preflight.json` 生成 `result.json`（status/局限/不确定）；`scripts/selfcheck.py`：契约闸门。
- 文档：SKILL / README / DESIGN / SUBMISSION / VERIFICATION / templates / examples（合成演示）。
- 本地验证：9 图 × 6 要求 = 54 次运行全 `all_pass=true`；代表性与负测试见 `VERIFICATION.md`。
