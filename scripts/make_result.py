#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_result.py — 生成平台统一约定的 result.json（基于真实导出的 preflight.json）。

用法:
    python3 scripts/make_result.py --input <要求.json> --out <输出目录> [--case <case.json>]

只读 preflight.json 与要求文件，不修改导出图；不会把失败的检查写成成功。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone

SKILL_NAME = "sci-figure-export-preflight"
SKILL_VERSION = "1.0"


def _load(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return default


def _required_keys(req):
    fmt = str(req.get("format") or "").upper()
    keys = ["format", "width_mm", "height_mm"]
    if fmt == "TIFF":
        keys += ["dpi", "color_mode"]
        if str(req.get("compression") or "").upper() == "LZW":
            keys.append("compression")
    if fmt in ("PDF", "EPS"):
        keys += ["fonts", "min_line_width_pt"]
    if not req.get("transparency_allowed", False):
        keys.append("transparency")
    keys.append("file_size_mb")
    return keys


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="requirement JSON path")
    ap.add_argument("--out", required=True, help="output directory (contains the exported file & preflight.json)")
    ap.add_argument("--case", default=None, help="optional case.json for case_id")
    args = ap.parse_args(argv)

    req = _load(args.input, {}) or {}
    pre = _load(os.path.join(args.out, "preflight.json"), None)
    case = _load(args.case, {}) if args.case else None

    case_id = None
    if isinstance(case, dict):
        for k in ("case_id", "id", "caseId", "name"):
            if case.get(k):
                case_id = str(case[k])
                break
    if not case_id:
        case_id = str(req.get("case_id") or os.path.splitext(str(req.get("file_name") or "case"))[0])

    file_name = str(req.get("file_name") or "")
    art = os.path.join(args.out, os.path.basename(file_name)) if file_name else ""
    art_exists = bool(art and os.path.exists(art))

    limitations = []
    uncertainty = []
    checks = {}
    all_pass = False
    if pre is None:
        limitations.append("preflight.json 不存在：导出脚本未运行或失败")
    else:
        checks = pre.get("checks") or {}
        all_pass = bool(pre.get("all_pass")) and all(bool(v.get("pass")) for v in checks.values())
        reqkeys = _required_keys(req)
        missing = [k for k in reqkeys if k not in checks]
        if missing:
            limitations.append("preflight.json 缺少必填检查项: " + ", ".join(missing))
            all_pass = False
        failed = [k for k, v in checks.items() if not v.get("pass")]
        if failed:
            limitations.append("未通过的检查项: " + ", ".join(failed) + "（以 preflight.json 实测为准，未修改数值）")
    if not art_exists:
        limitations.append(f"导出文件不存在: {file_name}")
    if not req.get("fonts") and str(req.get("format")).upper() in ("PDF", "EPS"):
        uncertainty.append("要求未指定 fonts 模式，按默认 TrueType 嵌入处理")

    status = "success" if (all_pass and art_exists) else ("partial" if art_exists else "failed")
    result = {
        "case_id": case_id,
        "status": status,
        "skill": {"name": SKILL_NAME, "version": SKILL_VERSION},
        "requirement": {
            k: req.get(k) for k in ("journal", "file_name", "format", "width_mm", "max_height_mm",
                                    "dpi", "color_mode", "compression", "transparency_allowed",
                                    "fonts", "min_line_width_pt", "max_file_size_mb")
        },
        "outputs": {
            "artwork": os.path.basename(file_name) if file_name else None,
            "preflight": "preflight.json",
            "artwork_exists": art_exists,
        },
        "all_pass": bool(all_pass),
        "checks": checks,
        "sources": [
            {"path": os.path.basename(args.input), "role": "requirement"},
            {"path": os.path.basename(file_name), "role": "exported_artwork", "exists": art_exists},
            {"path": "preflight.json", "role": "measured_preflight", "exists": pre is not None},
        ]
        + ([{"path": os.path.basename(args.case), "role": "case"}] if args.case else []),
        "limitations": limitations,
        "uncertainty": uncertainty,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    out_path = os.path.join(args.out, "result.json")
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"RESULT {status} all_pass={str(all_pass).lower()} -> {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
