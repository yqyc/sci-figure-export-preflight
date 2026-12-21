# VERIFICATION — 本地验证记录

环境：Windows，Python 3.13.14，matplotlib 3.11.2，numpy 2.5.5，Pillow 13.0.0，pymupdf(fitz) 2.3。所有产物由本包 `export_artwork.py` 生成，`preflight.json` 为对写出文件的实测。

## 1. 回归矩阵（9 图 × 6 要求 = 54 次运行）

自写测试图稿（`_qa/figs/`，非评测案例）：

| 图 | 覆盖点 |
|---|---|
| `fig_test` | 折线（细线 0.3pt）、柱（半透明 0.5 + 细边 0.2）、scatter（alpha 0.4）、网格、图例、注释、mathtext 标题 |
| `fig_bar_error` | 误差棒（elinewidth/capthick 0.25）、柱框 0.2、趋势线 0.3、注释箭头 0.3、虚线、图例、网格 |
| `fig_imshow` | imshow 热图（内嵌位图）+ colorbar（含旋转 colorbar label） |
| `fig_cn` | 中文标题/xlabel/ylabel/图例（CJK 字体回退） |
| `fig_subplots` | 2×2 子图 + `constrained_layout=True` + suptitle + 细刻度/细 spine/细网格 |
| `fig_contour` | `contour`（linewidths 0.2）+ `clabel` 内联标签 + `contourf`（alpha 0.6） |
| `fig_rot` | 旋转 40° 刻度标签（ha=right）、两行标题、多行注释 + 箭头、axes 内文字 |
| `fig_alpha` | `fill_between`(alpha 0.35) + scatter(alpha 0.45) + 柱(alpha 0.4)，`transparency_allowed=false` |
| `fig_long` | 窄幅（60mm）超长标题/轴标签/旋转刻度——裁切防护 |

要求变体（`base`: width 89 mm, max_height 240 mm, dpi 300, transparency_allowed false, min_line_width_pt 0.5, max_file_size_mb 10）：

| 变体 | format | fonts | 其它 |
|---|---|---|---|
| `pdf_embed` | PDF | embed | — |
| `pdf_outline` | PDF | outline | — |
| `eps_embed` | EPS | embed | — |
| `eps_outline` | EPS | outline | — |
| `tiff_lzw` | TIFF | null | compression=LZW, min_line_width_pt=null |
| `tiff_rgb` | TIFF | null | compression=null, min_line_width_pt=null |

**结果：54/54 `preflight.all_pass = true`，0 FAIL / 0 CRASH，总耗时 160.1 s（平均 ~3 s/案例）。**

抽查渲染（pymupdf 转 PNG 目视）：
- `pdf_outline` 与 `pdf_embed` 同图对照：标题、坐标轴标签、刻度、图例、多行注释、旋转刻度位置一致；`colorbar` 的 `signal` 标签在转曲版正确出现在右侧。
- `fig_contour` outline：等高线内联 `clabel` 数字以轮廓形式可见，无字体残留。
- `fig_alpha` embed/outline：半透明图层按白底拼合为浅色，无 alpha 残留。
- `fig_long`（60 mm 宽、超长标题）：自动排版/缩字后标题完整不裁切。

## 2. 关键实测值样例

`fig_test / pdf_embed`（`preflight.json`）：
`format=PDF, width_mm=89.0, height_mm=66.75, fonts=TrueType, min_line_width_pt=0.5, transparency=none, file_size_mb≈0.019`，`all_pass=true`。

`fig_test / tiff_lzw`：`format=TIFF, width_mm=88.98, height_mm=66.72, dpi=300.0, color_mode=RGB, compression=LZW, transparency=none, file_size_mb≈0.076`，`all_pass=true`。

`fig_test / tiff_cmyk`（`transparency_allowed=true`）：`color_mode=CMYK, file_size_mb≈3.16`，`all_pass=true`。

`fig_test / tiff_gray`：`color_mode=Grayscale, width_mm=88.98, dpi=300.0, file_size_mb≈0.79`，`all_pass=true`。

`fig_imshow / pdf_embed`：内嵌位图有效 `dpi=300.0`（保存 dpi 与像素/显示尺寸一致），`fonts=TrueType`，位图检测通过。

`fig_cn / pdf_embed`：中文字体以 TrueType 嵌入（Type0/Identity-H，fitz 可渲染并提取文字，65 字符）；`pdf_outline`：`fonts=[]`、`get_text()==''`。

`fig_test / eps_embed`：`/FontType 42` 存在，`width_mm=89.0, height_mm=66.75, min_line_width_pt=0.5`。

高度封顶用例（宽 89 mm、`max_height_mm=40`、文件名含中文与空格 `图2 final.pdf`）：`width_mm=89.0, height_mm=40.0`，`all_pass=true`，渲染无裁切。

大图用例（TIFF，`width_mm=120`、`dpi=600`、LZW）：`width_mm=119.97, dpi=600.0, file_size_mb≈0.33`，`all_pass=true`。

## 3. 负测试

| 用例 | 期望 | 实测 |
|---|---|---|
| 缺作图脚本 | 退出码 1、明确 ERROR | `rc=1`，`ERROR: FileNotFoundError: figure script not found: ...` |
| `format="JPG"` | 退出码 1、不伪造文件 | `rc=1`，`ERROR: ValueError: unsupported format: 'JPG'` |
| `max_file_size_mb=0.0001` | 如实失败，不谎报 | `preflight.file_size_mb.pass=false`（measured 0.0187），`all_pass=false`；`make_result` 写 `status=partial` 且 `limitations=["未通过的检查项: file_size_mb（以 preflight.json 实测为准，未修改数值）"]`；`selfcheck` 打 `WARN` 仍 `PASS`（契约齐全） |
| 篡改 `preflight.json`（删 `min_line_width_pt`） | selfcheck 拦下 | `FAIL: preflight.checks 缺必填键: min_line_width_pt`，`rc=1` |

## 4. examples 三步流程

`examples/demo_requirement_pdf.json` → `all_pass=true`，2.89 s；`..._pdf_outline.json` → `all_pass=true`，2.79 s；`..._tiff.json` → `all_pass=true`，1.3 s；三者 `make_result` 均 `RESULT success`、`selfcheck` 均 `PASS`。

## 6. v1.1 增量验证

- **自动 result.json**：`export_artwork.py` 直接运行后输出目录即含 `<file_name>`、`preflight.json`、`result.json`；`result.json` 的 `all_pass/status/checks` 与 preflight 完全一致（`status=success` 当且仅当 `all_pass=true` 且文件存在）。4 图 × 6 变体回归 24/24 `all_pass=true`（103.7 s），目录中均自动出现 `result.json`。
- **case.json / output_contract**：同目录 `case.json` 含 13 个契约字段（`list[str]` 形态）并写入 `case_id=case-s06-demo`：映射 12/13（`exported_file=Fig2.pdf`、`preflight_file=preflight.json`、`checks` 为 checks 对象、`file_size_mb=0.019`、`fonts=TrueType`、`transparency=none`、`artifacts=outputs` 等），仅故意编造的 `unknown_custom_report` 为 `null` 并记入 `_contract.missing` 与 `uncertainty`。
- **JSON-Schema 形态 + 嵌套/别名要求**：`requirements` 嵌套 + `dimensions.width_cm=8.9` + `resolution_dpi` + `fonts="embedded"` + `transparency_allowed="no"` → 解析为 `width_mm=89.0 / fonts=embed / transparency_allowed=false`；JSON-Schema `properties` 契约 4/4 全部映射（`artifact_path=nested.pdf`、`preflight_report=preflight.json`、`overall_pass=true`、`status_text=success`），`preflight all_pass=true`。
- **异常兜底**：缺作图脚本 → 退出码 4、stderr 仅一行 `ERROR: FileNotFoundError: ...`、输出目录仍有 `preflight.json`（7 项 `pass:false`）与 `result.json`（`status=failed, success=false, error_type=FileNotFoundError`）；非法格式同理。
- **重叠/裁切兜底**：9 个测试图布局后文字重叠计数全为 0（一个故意把两段文字放在同一位置的测试图除外）；超窄长标题在 60 mm 下自动缩字至完整显示。

## 5. 复现命令

```bash
# 单案例
python3 export_artwork.py examples/demo_requirement_pdf.json examples/demo_fig.py out_demo
python3 scripts/make_result.py --input examples/demo_requirement_pdf.json --out out_demo
python3 scripts/selfcheck.py --out out_demo --req examples/demo_requirement_pdf.json

# 回归（需要测试图稿目录）
python3 _qa/run_matrix.py
```
