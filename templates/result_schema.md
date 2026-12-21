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

## result.json（`export_artwork.py` 自动写出；`scripts/make_result.py` 可刷新）

| 字段 | 含义 |
|---|---|
| `case_id` | 案例 id（自动发现 `case.json` 的 `case_id`/`caseId`/`id`；没有时用要求里的 case_id 或文件名去扩展名） |
| `status` / `success` | `success`（文件存在且全过）/ `partial`（有文件但有检查未过）/ `failed`（异常或无文件）；`success` 为布尔便捷字段 |
| `all_pass` | 与 preflight 一致 |
| `file` / `file_name` / `format` / `preflight_file` | 产物文件名、格式与 preflight 文件名 |
| `preflight` / `checks` / `metrics` / `required` / `passes` / `failures` | 完整实测报告与按项展开 |
| `outputs` / `files` / `artifacts` | 输出文件清单（`artifacts` 为 `{path, role}` 列表） |
| `limitations` / `uncertainty` / `changes` / `sources` / `summary` | 诚实边界、来源与摘要 |
| `requirement` / `environment` / `generator` / `generated_at` | 要求回显、依赖版本、生成器与 UTC 时间 |
| `output_contract` / `_contract` | 若发现 `case.json` 的 `output_contract`：字段清单、`mapped`、`missing`；各字段值写在顶层同名键 |
| `error_type` / `error` | 仅失败时：异常类型与信息 |

## 命令行

```
python3 export_artwork.py <要求.json> <作图脚本.py> <输出目录>
python3 scripts/make_result.py --input <要求.json> --out <输出目录> [--case <case.json>]
python3 scripts/selfcheck.py --out <输出目录> --req <要求.json>
```
