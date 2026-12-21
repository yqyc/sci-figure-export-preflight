#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selfcheck.py — 交付前闸门：核对导出文件与 preflight.json 是否符合评测契约。

用法:
    python3 scripts/selfcheck.py --out <输出目录> --req <要求.json>

只检查"文件与字段契约是否齐全、内部是否自洽"；不重新导出、不改文件。
退出码 0 = PASS，1 = FAIL。
"""
from __future__ import annotations

import argparse
import json
import os
import sys


def _load(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return default


def required_keys(req):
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
    ap.add_argument("--out", required=True)
    ap.add_argument("--req", required=True)
    args = ap.parse_args(argv)

    probs, warns = [], []
    req = _load(args.req, None)
    if not isinstance(req, dict):
        print("FAIL: 要求文件不可读: " + args.req)
        return 1
    fmt = str(req.get("format") or "").upper()
    file_name = str(req.get("file_name") or "")
    art = os.path.join(args.out, os.path.basename(file_name)) if file_name else ""
    if not file_name:
        probs.append("要求缺少 file_name")
    elif not os.path.exists(art):
        probs.append(f"导出文件不存在: {os.path.basename(file_name)}")
    elif os.path.getsize(art) == 0:
        probs.append("导出文件为空")

    pre_path = os.path.join(args.out, "preflight.json")
    pre = _load(pre_path, None)
    if not isinstance(pre, dict):
        probs.append("preflight.json 不存在或不是 JSON")
    else:
        if pre.get("file") != file_name:
            probs.append(f"preflight.file != file_name（{pre.get('file')!r} vs {file_name!r}）")
        checks = pre.get("checks")
        if not isinstance(checks, dict) or not checks:
            probs.append("preflight.checks 缺失或为空")
            checks = {}
        for k in required_keys(req):
            if k not in checks:
                probs.append(f"preflight.checks 缺必填键: {k}")
        for k, v in checks.items():
            if not isinstance(v, dict):
                probs.append(f"checks[{k}] 不是对象")
                continue
            for must in ("required", "measured", "pass"):
                if must not in v:
                    probs.append(f"checks[{k}] 缺字段 {must}")
            if "pass" in v and not isinstance(v["pass"], bool):
                probs.append(f"checks[{k}].pass 不是布尔值")
            if "measured" in v and v["measured"] is None:
                probs.append(f"checks[{k}].measured 为 null")
        if "all_pass" not in pre or not isinstance(pre.get("all_pass"), bool):
            probs.append("preflight.all_pass 缺失或不是布尔值")
        elif checks and bool(pre["all_pass"]) != all(bool(v.get("pass")) for v in checks.values() if isinstance(v, dict)):
            probs.append("preflight.all_pass 与各 check.pass 不一致")
        else:
            failed = [k for k, v in checks.items() if isinstance(v, dict) and v.get("pass") is False]
            if failed:
                warns.append("有未通过的检查项（如实记录即可）: " + ", ".join(failed))

    res_path = os.path.join(args.out, "result.json")
    if os.path.exists(res_path):
        rs = _load(res_path, None)
        if not isinstance(rs, dict):
            probs.append("result.json 不是合法 JSON")
        else:
            if rs.get("status") not in ("success", "partial", "failed"):
                probs.append("result.json.status 不在 success/partial/failed")
            if isinstance(pre, dict) and bool(rs.get("all_pass")) != bool(pre.get("all_pass")):
                probs.append("result.json.all_pass 与 preflight 不一致")
            if isinstance(pre, dict) and pre.get("all_pass") and rs.get("status") != "success":
                probs.append("preflight 全通过但 result.status 不是 success")
    else:
        warns.append("还没有 result.json（运行 scripts/make_result.py 生成）")

    if probs:
        print("FAIL:")
        for p in probs:
            print("  -", p)
        return 1
    for w in warns:
        print("WARN:", w)
    print(f"PASS: 契约齐全（{fmt}, file={file_name}, checks={len(pre.get('checks', {})) if isinstance(pre, dict) else 0}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
