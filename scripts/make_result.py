#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_result.py — 由真实 preflight.json 生成/刷新平台统一约定的 result.json。

用法:
    python3 scripts/make_result.py --input <要求.json> --out <输出目录> [--case <case.json>]

export_artwork.py 直接运行时已经会自动写 result.json；本脚本用于补写/刷新/复用同一套组装逻辑。
只读 preflight.json 与要求文件，不修改导出图；不会把失败的检查写成成功。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import export_artwork as core  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="requirement JSON path")
    ap.add_argument("--out", required=True, help="output directory (contains the exported file & preflight.json)")
    ap.add_argument("--case", default=None, help="optional case.json for case_id / output_contract")
    args = ap.parse_args(argv)

    raw = core._load_json_file(args.input, {}) or {}
    req = core.normalize_requirement(raw)
    pre = core._load_json_file(os.path.join(args.out, "preflight.json"), None)
    if pre is None:
        pre = core._failed_preflight(req)
    case = None
    if args.case:
        case = core._load_json_file(args.case, {}) or {}
        case["_path"] = os.path.abspath(args.case)
    else:
        case = core.discover_case(args.input, "", raw)
    result = core.compose_result(req, pre, os.path.abspath(args.out), req.get("file_name"),
                                 args.input, None, case, raw)
    out_path = core._write_result_file(os.path.abspath(args.out), result)
    print(f"RESULT {result.get('status')} all_pass={str(result.get('all_pass')).lower()} -> {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
