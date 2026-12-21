# 输出字段速查（result.json / preflight.json）

## preflight.json（导出目录必交）

```json
{
  "file": "<file_name>",
  "checks": {
    "format":            {"required": "PDF|EPS|TIFF", "measured": "<实际格式>", "pass": true},
    "width_mm":          {"required": 89,             "measured": 89.0,        "pass": true},
    "height_mm":         {"required": "<= 240",       "measured": 66.75,       "pass": true},
    "dpi":               {"required": 300,            "measured": 300.0,       "pass": true},
    "color_mode":        {"required": "RGB",          "measured": "RGB",       "pass": true},
    "compression":       {"required": "LZW",          "measured": "LZW",       "pass": true},
    "fonts":             {"required": "embed|outline","measured": "TrueType|outline", "pass": true},
    "min_line_width_pt": {"required": ">= 0.5",       "measured": 0.5,         "pass": true},
    "transparency":      {"required": "none",         "measured": "none",      "pass": true},
    "file_size_mb":      {"required": "<= 5",         "measured": 0.019,       "pass": true}
  },
  "all_pass": true
}
```

必填键：
- 所有格式：`format`、`width_mm`、`height_mm`、`file_size_mb`
- TIFF：`dpi`、`color_mode`；`compression == "LZW"` 时再加 `compression`
- PDF / EPS：`fonts`、`min_line_width_pt`；含内嵌位图时再加 `dpi`
- `transparency_allowed == false`：`transparency`

每项必须含 `required`、`measured`、`pass`（布尔）；`all_pass` 为所有 `pass` 的与。

## result.json（`scripts/make_result.py` 生成）

| 字段 | 含义 |
|---|---|
| `case_id` | 案例 id（来自 `--case` 的 case.json，或要求里的 case_id，或文件名去扩展名） |
| `status` | `success`（文件存在且全过）/ `partial`（有文件但有检查未过）/ `failed`（无导出文件） |
| `skill` | `{name, version}` |
| `requirement` | 12 字段要求回显 |
| `outputs` | `{artwork, preflight, artwork_exists}` |
| `all_pass` | 与 preflight 一致 |
| `checks` | 复制 preflight 的 checks |
| `sources` | 输入/输出文件角色清单 |
| `limitations` | 未通过检查项或缺文件说明（无则空数组） |
| `uncertainty` | 不确定项（如未指定 fonts 模式） |
| `generated_at` | UTC 时间戳 |

## 命令行

```
python3 export_artwork.py <要求.json> <作图脚本.py> <输出目录>
python3 scripts/make_result.py --input <要求.json> --out <输出目录> [--case <case.json>]
python3 scripts/selfcheck.py --out <输出目录> --req <要求.json>
```
