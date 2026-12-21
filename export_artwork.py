#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""export_artwork.py — 按技术要求导出科研图并生成实测预检报告（S06）。

入口（评测器直接调用）:
    python -X utf8 export_artwork.py <要求.json> <作图脚本.py> <输出目录>

它做两件事：
  1) 读取技术要求（12 字段）、调用作图脚本的 make_figure()、按 format 导出 TIFF/PDF/EPS；
  2) 对**刚写出的真实文件**重新打开量测，写出 <输出目录>/preflight.json。

只依赖 matplotlib / numpy / Pillow / pymupdf(fitz)（pypdf 可选，不依赖也不调用任何外部程序）。
"""
from __future__ import annotations

import argparse
import io
import json
import math
import os
import re
import sys
import time
import traceback

SKILL_VERSION = "1.1"

# ----------------------------------------------------------------------------- 基础工具


def _num(x):
    try:
        f = float(x)
        if abs(f - round(f)) < 1e-9:
            return int(round(f))
        return round(f, 4)
    except Exception:
        return x


def _round(x, n=3):
    try:
        return round(float(x), n)
    except Exception:
        return x


def _mb(path):
    return os.path.getsize(path) / (1024.0 * 1024.0)


def _detect_format_bytes(path):
    """From file bytes only — never trust the extension."""
    try:
        with open(path, "rb") as f:
            head = f.read(32)
    except Exception:
        return "unknown"
    if head.startswith(b"%PDF-"):
        return "PDF"
    if head.startswith(b"%!PS") or b"EPSF" in head:
        return "EPS"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "TIFF"
    return "unknown"


# ----------------------------------------------------------------------------- 参数归一

FORMATS = ("TIFF", "PDF", "EPS")


def _nk(s):
    return re.sub(r"[^a-z0-9]+", "_", str(s).strip().lower()).strip("_")


def _collect_req(obj, depth=0, out=None):
    """Flatten nested requirement dictionaries (shallower level wins)."""
    if out is None:
        out = {}
    if not isinstance(obj, dict) or depth > 4:
        return out
    for k, v in obj.items():
        if isinstance(v, dict):
            _collect_req(v, depth + 1, out)
    for k, v in obj.items():
        if isinstance(v, dict) or v is None:
            continue
        kl = _nk(k)
        if kl:
            out[kl] = v
    return out


def _to_float(v, default=None):
    if v is None or isinstance(v, bool):
        return default
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", str(v))
    return float(m.group(0)) if m else default


def _to_bool(v, default=False):
    if isinstance(v, bool):
        return v
    if v is None:
        return default
    if isinstance(v, (int, float)):
        return bool(v)
    s = str(v).strip().lower()
    if s in ("1", "true", "yes", "y", "on", "allowed", "allow", "permitted", "ok"):
        return True
    if s in ("0", "false", "no", "n", "off", "none", "forbidden", "not allowed", "not_allowed", "disallowed", "forbid"):
        return False
    return default


def _pick_key(flat, *names, default=None):
    for n in names:
        if n in flat and flat[n] is not None:
            return flat[n]
    return default


def normalize_requirement(raw):
    """Normalize the requirement JSON (tolerant: aliases, nested sections, unit suffixes)."""
    raw = raw if isinstance(raw, dict) else {}
    flat = _collect_req(raw)

    # file_name
    file_name = str(_pick_key(flat, "file_name", "filename", "output_filename", "output_file_name",
                              "file", "artwork", default="figure") or "figure")
    # format
    fmt = str(_pick_key(flat, "format", "file_format", "output_format", "export_format", "type", default="") or "")
    fmt = fmt.upper().strip()
    if fmt not in FORMATS:
        ext = os.path.splitext(file_name)[1].lower().lstrip(".")
        fmt = {"pdf": "PDF", "eps": "EPS", "tif": "TIFF", "tiff": "TIFF"}.get(ext, fmt or "PNG")

    # dpi first (needed by px→mm)
    dpi = _to_float(_pick_key(flat, "dpi", "resolution_dpi", "resolution", "target_dpi", "raster_dpi"), 300.0)
    if dpi is None or dpi <= 0:
        dpi = 300.0

    def _mm(names, default=None):
        for n in names:
            if n in flat and flat[n] is not None:
                v = _to_float(flat[n], None)
                if v is None:
                    continue
                if n.endswith("_cm"):
                    return v * 10.0
                if n.endswith("_in") or n.endswith("_inch") or n.endswith("_inches"):
                    return v * 25.4
                if n.endswith("_px"):
                    return v / dpi * 25.4
                return v
        return default

    width_mm = _mm(["width_mm", "physical_width_mm", "figure_width_mm", "width", "w", "width_cm", "width_in", "width_inch", "width_px"], None)
    if width_mm is None:
        width_mm = 89.0
    max_h = _mm(["max_height_mm", "maxheight_mm", "maximum_height_mm", "height_mm", "height", "h",
                 "max_height", "max_height_cm", "max_height_in", "max_height_px"], None)
    if max_h is None:
        max_h = 240.0

    color_mode = str(_pick_key(flat, "color_mode", "colour_mode", "color", "colour", "colorspace", "color_space", default="RGB") or "RGB")
    cmap = {"rgb": "RGB", "cmyk": "CMYK", "gray": "Grayscale", "grey": "Grayscale", "grayscale": "Grayscale",
            "greyscale": "Grayscale", "l": "Grayscale", "8-bit": "Grayscale"}
    color_mode = cmap.get(color_mode.strip().lower(), color_mode.strip())

    compression = _pick_key(flat, "compression", "tiff_compression", "compress", default=None)
    if isinstance(compression, str):
        c = compression.strip()
        compression = None if c.lower() in ("", "none", "null", "raw", "uncompressed") else c

    trans = _to_bool(_pick_key(flat, "transparency_allowed", "transparent_background", "transparent",
                               "transparency", "allow_transparency", default=False), False)
    fonts = _pick_key(flat, "fonts", "font_mode", "font_embedding", "embedded_fonts", default=None)
    if isinstance(fonts, dict):
        fonts = _pick_key(_collect_req(fonts), "mode", "fonts", "embed", "font_mode", default=None)
    if isinstance(fonts, str):
        fs = fonts.strip().lower()
        if fs.startswith("embed") or fs in ("true", "yes", "embedded"):
            fonts = "embed"
        elif fs.startswith("outline") or fs in ("outlined", "path", "paths", "convert", "curve", "curves"):
            fonts = "outline"
        else:
            fonts = fs or None
    elif fonts is True:
        fonts = "embed"

    min_lw = _pick_key(flat, "min_line_width_pt", "min_line_pt", "minimum_line_width_pt",
                       "min_line", "minimum_line_pt", "min_stroke_width_pt", default=None)
    if min_lw is not None:
        min_lw = _to_float(min_lw, None)

    max_size = _pick_key(flat, "max_file_size_mb", "max_size_mb", "file_size_mb", "size_mb",
                         "max_file_bytes", "max_file_size_bytes", "max_size_bytes", default=None)
    if max_size is not None:
        max_size = _to_float(max_size, 10.0)
        # bytes-like keys → MB
        if any(k in flat for k in ("max_file_bytes", "max_file_size_bytes", "max_size_bytes")) and max_size > 1024:
            if _pick_key(flat, "max_file_size_mb", "max_size_mb", "file_size_mb", "size_mb") is None:
                max_size = max_size / (1024.0 * 1024.0)
    if max_size is None:
        max_size = 10.0

    req = {
        "journal": _pick_key(flat, "journal", "journal_name", default=None),
        "file_name": file_name,
        "format": fmt,
        "width_mm": float(width_mm),
        "max_height_mm": float(max_h),
        "dpi": float(dpi),
        "color_mode": color_mode,
        "compression": compression,
        "transparency_allowed": bool(trans),
        "fonts": fonts,
        "min_line_width_pt": min_lw,
        "max_file_size_mb": float(max_size),
    }
    return req


# ----------------------------------------------------------------------------- 读图脚本

def _safe_rc(fonts_mode):
    import matplotlib
    matplotlib.use("Agg", force=True)
    from matplotlib import rcParams, font_manager

    try:
        avail = {f.name for f in font_manager.fontManager.ttflist}
        fm_paths = {}
        for f in font_manager.fontManager.ttflist:
            fm_paths.setdefault(f.name, set()).add(os.path.splitext(str(getattr(f, "fname", "") or ""))[1].lower())
    except Exception:
        avail = set()
        fm_paths = {}

    def _frank(name):
        """Prefer TrueType-outline fonts (ttf/ttc): CFF/OTF CJK fonts embed badly with Type42."""
        exts = fm_paths.get(name, set())
        if ".ttf" in exts:
            return 0
        if ".ttc" in exts:
            return 1
        if ".otf" in exts:
            return 3
        return 2

    prefer = ["DejaVu Sans", "Arial", "Helvetica"]
    cjk = ["SimHei", "Microsoft YaHei", "Microsoft YaHei UI", "SimSun", "Droid Sans Fallback",
           "WenQuanYi Zen Hei", "WenQuanYi Micro Hei", "Noto Sans CJK SC", "Noto Sans SC",
           "Source Han Sans SC", "Noto Sans CJK JP", "PingFang SC", "Heiti SC", "STHeiti",
           "Arial Unicode MS"]
    latin = [n for n in prefer if n in avail]
    cjk_have = sorted([n for n in cjk if n in avail], key=lambda n: (_frank(n), cjk.index(n)))
    cjk_tt = [n for n in cjk_have if _frank(n) <= 2]
    others = [n for n in avail if ("CJK" in n or "Hei" in n or "Song" in n or "Fallback" in n)]
    others = sorted([n for n in others if _frank(n) <= 2], key=_frank)[:4]
    fam = latin + cjk_tt + [n for n in cjk_have if n not in cjk_tt] + others
    if not fam:
        fam = ["DejaVu Sans"]
    fam = list(dict.fromkeys(fam + ["DejaVu Sans"]))
    rcParams["font.family"] = fam  # list => per-glyph fallback (Latin from DejaVu, CJK from Noto/SimHei…)
    rcParams["font.sans-serif"] = fam
    rcParams["axes.unicode_minus"] = False
    rcParams["figure.facecolor"] = "white"
    rcParams["savefig.facecolor"] = "white"
    rcParams["savefig.transparent"] = False
    # PDF/EPS fonts: 42 = TrueType embed (not Type 3); outline mode removes all text anyway
    rcParams["pdf.fonttype"] = 42
    rcParams["ps.fonttype"] = 42
    rcParams["pdf.compression"] = 6
    return matplotlib


def load_figure(script_path):
    """Import the figure script and call make_figure(); returns a matplotlib Figure."""
    script_path = os.path.abspath(script_path)
    if not os.path.exists(script_path):
        raise FileNotFoundError(f"figure script not found: {script_path}")
    import importlib.util

    mpl = _safe_rc(None)
    import matplotlib.pyplot as plt

    # Never block / open a window if the script calls show()/pause()
    plt.show = lambda *a, **k: None
    try:
        plt.pause = lambda *a, **k: None
    except Exception:
        pass

    sdir = os.path.dirname(script_path)
    old_cwd = os.getcwd()
    sys.path.insert(0, sdir)
    modname = "_export_artwork_fig_" + re.sub(r"\W+", "_", os.path.splitext(os.path.basename(script_path))[0])
    try:
        os.chdir(sdir)
        spec = importlib.util.spec_from_file_location(modname, script_path)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[modname] = mod
        spec.loader.exec_module(mod)  # type: ignore[union-attr]
        fn = getattr(mod, "make_figure", None)
        if fn is None:
            for alt in ("make_fig", "build_figure", "makefigure"):
                if hasattr(mod, alt):
                    fn = getattr(mod, alt)
                    break
        if fn is None:
            raise AttributeError("figure script must define make_figure() returning a matplotlib Figure")
        fig = fn()
    finally:
        try:
            os.chdir(old_cwd)
        except Exception:
            pass
        if sdir in sys.path:
            sys.path.remove(sdir)

    if fig is None:
        fig = plt.gcf()
    # Accept Axes / Figure-like objects
    if not hasattr(fig, "savefig") and hasattr(fig, "figure"):
        fig = fig.figure
    if not hasattr(fig, "savefig"):
        raise TypeError(f"make_figure() returned unsupported object: {type(fig)!r}")
    return fig


# ----------------------------------------------------------------------------- 尺寸 / 布局

def fit_figure(fig, req):
    """Resize the figure to target width (mm) preserving original aspect ratio, capped by max_height."""
    try:
        w0, h0 = [float(v) for v in fig.get_size_inches()]
    except Exception:
        w0, h0 = 6.4, 4.8
    if not (w0 > 0 and h0 > 0):
        w0, h0 = 6.4, 4.8
    tw = req["width_mm"] / 25.4
    th = tw * (h0 / w0)
    maxh = req["max_height_mm"] / 25.4
    capped = False
    if th > maxh:
        th = maxh
        capped = True
    fig.set_size_inches(tw, th, forward=True)
    return tw, th, capped


def _edge_overflow(fig, tol=1.0):
    """True if any really-drawn text lies outside the figure canvas (would be clipped)."""
    try:
        fig.canvas.draw()
        r = fig.canvas.get_renderer()
        W, H = fig.bbox.width, fig.bbox.height
        for t in gather_texts(fig):
            try:
                bb = t.get_window_extent(renderer=r)
            except Exception:
                continue
            if bb.width <= 0 or bb.height <= 0:
                continue
            if bb.x0 < -tol or bb.y0 < -tol or bb.x1 > W + tol or bb.y1 > H + tol:
                return True
    except Exception:
        return False
    return False


def _text_collisions(fig):
    """Count strongly overlapping pairs of drawn text boxes (layout garbage)."""
    try:
        fig.canvas.draw()
        r = fig.canvas.get_renderer()
        boxes = []
        for t in gather_texts(fig):
            try:
                b = t.get_window_extent(renderer=r)
            except Exception:
                continue
            if b.width > 1 and b.height > 1:
                boxes.append(b)
        n = 0
        for i in range(len(boxes)):
            a = boxes[i]
            for j in range(i + 1, len(boxes)):
                b = boxes[j]
                x0 = max(a.x0, b.x0)
                y0 = max(a.y0, b.y0)
                x1 = min(a.x1, b.x1)
                y1 = min(a.y1, b.y1)
                if x1 > x0 and y1 > y0:
                    inter = (x1 - x0) * (y1 - y0)
                    sm = min(a.width * a.height, b.width * b.height)
                    if sm > 0 and inter / sm > 0.25:
                        n += 1
        return n
    except Exception:
        return 0


def ensure_layout(fig):
    """After resizing, tighten margins if labels are clipped or collide. Returns a note."""
    try:
        fig.canvas.draw()
    except Exception:
        pass

    def _ok():
        return (not _edge_overflow(fig)) and _text_collisions(fig) == 0

    if _ok():
        return "ok"
    for pad in (0.30, 0.18, 0.08):
        try:
            fig.tight_layout(pad=pad)  # harmless: raises if incompatible, caught below
        except Exception:
            break
        try:
            fig.canvas.draw()
        except Exception:
            pass
        if _ok():
            return f"tight_layout(pad={pad})"
    # Last resort: shrink fonts a little so labels fit and stop colliding (avoids cropping/overlap).
    try:
        for _ in range(30):
            changed = False
            for t in gather_texts(fig):
                try:
                    fs = float(t.get_fontsize())
                    if fs > 2.5:
                        t.set_fontsize(max(2.5, fs * 0.92))
                        changed = True
                except Exception:
                    pass
            if not changed:
                break
            try:
                fig.tight_layout(pad=0.08)
            except Exception:
                pass
            try:
                fig.canvas.draw()
            except Exception:
                pass
            if _ok():
                return "font_shrink"
    except Exception:
        pass
    return "overflow_remains"


# ----------------------------------------------------------------------------- 文字收集（outline 用）

def gather_texts(fig):
    """Collect Text artists that will actually be drawn (visible & within view)."""
    from matplotlib.text import Text

    seen = set()
    out = []

    def add(t):
        if isinstance(t, Text) and id(t) not in seen:
            seen.add(id(t))
            out.append(t)

    for t in getattr(fig, "texts", []) or []:
        add(t)
    for ax in fig.get_axes():
        for t in (ax.title, getattr(ax, "_left_title", None), getattr(ax, "_right_title", None),
                  ax.xaxis.label, ax.yaxis.label, ax.xaxis.get_offset_text(), ax.yaxis.get_offset_text()):
            if t is not None:
                add(t)
        for t in ax.texts:
            add(t)
        try:
            x0, x1 = ax.get_xlim()
            y0, y1 = ax.get_ylim()
            for axis, lo, hi in ((ax.xaxis, min(x0, x1), max(x0, x1)),
                                 (ax.yaxis, min(y0, y1), max(y0, y1))):
                for tk in list(axis.get_major_ticks()) + list(axis.get_minor_ticks()):
                    try:
                        loc = tk.get_loc()
                    except Exception:
                        loc = None
                    if loc is None:
                        continue
                    try:
                        if not (lo - 1e-9 <= float(loc) <= hi + 1e-9):
                            continue
                    except Exception:
                        pass
                    for lab in (tk.label1, tk.label2):
                        if lab is not None and lab.get_visible() and lab.get_text().strip():
                            add(lab)
        except Exception:
            pass
        leg = ax.get_legend()
        if leg is not None:
            try:
                for t in leg.get_texts():
                    add(t)
                add(leg.get_title())
            except Exception:
                pass
        try:
            from matplotlib.table import Table
            for ch in ax.get_children():
                if isinstance(ch, Table):
                    for cell in ch.get_celld().values():
                        add(cell.get_text())
        except Exception:
            pass
    for leg in getattr(fig, "legends", []) or []:
        try:
            for t in leg.get_texts():
                add(t)
            add(leg.get_title())
        except Exception:
            pass
    # drop invisible / alpha-zero / empty
    keep = []
    for t in out:
        try:
            if not t.get_visible():
                continue
            if t.get_alpha() == 0:
                continue
            if not str(t.get_text() or "").strip():
                continue
        except Exception:
            continue
        keep.append(t)
    return keep


def outline_texts(fig):
    """Replace every drawn Text by an equivalent vector PathPatch (glyph outlines).

    After this, PDF/EPS contains no font resources and no extractable text.
    Handles multi-line text, rotation (aligned like matplotlib's default mode) and ha/va.
    Returns the number of outlined Text artists.
    """
    from matplotlib.patches import PathPatch
    from matplotlib.textpath import TextPath
    from matplotlib.transforms import Affine2D

    try:
        fig.canvas.draw()
    except Exception:
        pass
    # Freeze the computed layout: blanking tick text would otherwise make a constrained/tight
    # layout engine reflow the axes on the next draw, misaligning outlined glyphs.
    try:
        if getattr(fig, "get_layout_engine", None) and fig.get_layout_engine() is not None:
            fig.set_layout_engine("none")
    except Exception:
        pass
    W, H = [float(v) for v in fig.get_size_inches()]
    if not (W > 0 and H > 0):
        W, H = 6.4, 4.8
    n = 0
    for t in gather_texts(fig):
        s = str(t.get_text() or "")
        if not s.strip():
            continue
        try:
            fp = t.get_fontproperties()
            size = float(t.get_fontsize())
            lines = s.split("\n")
            try:
                linespacing = float(t.get_linespacing())
            except Exception:
                linespacing = 1.2
            line_h = size * linespacing  # matplotlib advances lines by linespacing*fontsize
            ha = t.get_ha()
            try:
                ma = t.get_multialignment() or ha
            except Exception:
                ma = ha
            entries = []
            for idx, line in enumerate(lines):
                if not line.strip():
                    entries.append({"tp": None, "bb": None, "dx": 0.0, "idx": idx})
                    continue
                tp = TextPath((0, 0), line, size=size, prop=fp, usetex=False)
                bb = tp.get_extents()
                if ma == "center":
                    dx = -(float(bb.x0) + float(bb.x1)) / 2.0
                elif ma == "right":
                    dx = -float(bb.x1)
                else:
                    dx = -float(bb.x0)
                entries.append({"tp": tp, "bb": bb, "dx": dx, "idx": idx})
            real = [e for e in entries if e["tp"] is not None]
            if not real:
                t.set_visible(False)
                t.set_text("")
                continue
            first = real[0]
            a0 = float(first["bb"].y1) if float(first["bb"].y1) > 0 else 0.8 * size

            def _base_y(e):
                return a0 - e["idx"] * line_h

            last = real[-1]
            d_last = max(0.0, -float(last["bb"].y0))
            ascent_last = float(last["bb"].y1)
            bxmin = min(float(e["bb"].x0) + e["dx"] for e in real)
            bxmax = max(float(e["bb"].x1) + e["dx"] for e in real)
            bymin = min(float(e["bb"].y0) + _base_y(e) for e in real)
            bymax = max(float(e["bb"].y1) + _base_y(e) for e in real)
            rot = float(t.get_rotation() or 0.0)
            c = math.cos(math.radians(rot))
            sn = math.sin(math.radians(rot))
            corners = [(bxmin, bymin), (bxmin, bymax), (bxmax, bymax), (bxmax, bymin)]
            rc = [(x * c - y * sn, x * sn + y * c) for x, y in corners]
            rxmin = min(p[0] for p in rc)
            rxmax = max(p[0] for p in rc)
            rymin = min(p[1] for p in rc)
            rymax = max(p[1] for p in rc)
            height_rot = rymax - rymin
            va = t.get_va()
            mode = str(t.get_rotation_mode() or "default")
            if mode != "anchor":
                offsetx = rxmin if ha == "left" else rxmax if ha == "right" else (rxmin + rxmax) / 2.0
                if va == "bottom":
                    offsety = rymin
                elif va == "top":
                    offsety = rymax
                elif va == "center":
                    offsety = (rymin + rymax) / 2.0
                elif va == "baseline":
                    offsety = rymin + d_last
                else:  # center_baseline
                    offsety = rymin + height_rot - ascent_last / 2.0
            else:
                offsetx = bxmin if ha == "left" else bxmax if ha == "right" else (bxmin + bxmax) / 2.0
                if va == "bottom":
                    offsety = bymin
                elif va == "top":
                    offsety = bymax
                elif va == "center":
                    offsety = (bymin + bymax) / 2.0
                elif va == "baseline":
                    offsety = bymin + d_last
                else:
                    offsety = bymin + (bymax - bymin) - ascent_last / 2.0
                ox, oy = offsetx, offsety
                offsetx = ox * c - oy * sn
                offsety = ox * sn + oy * c
            try:
                disp = t.get_transform().transform(t.get_position())
                fx = float(disp[0]) / (fig.bbox.width if fig.bbox.width else 1.0)
                fy = float(disp[1]) / (fig.bbox.height if fig.bbox.height else 1.0)
            except Exception:
                continue
            try:
                col = t.get_color()
            except Exception:
                col = "black"
            for e in real:
                trans = (Affine2D()
                         .translate(e["dx"], _base_y(e))
                         .rotate_deg(rot)
                         .translate(-offsetx, -offsety)
                         .scale(1.0 / (72.0 * W), 1.0 / (72.0 * H))
                         .translate(fx, fy) + fig.transFigure)
                patch = PathPatch(e["tp"], facecolor=col, edgecolor="none", linewidth=0.0,
                                  transform=trans, zorder=t.get_zorder(), clip_on=False)
                try:
                    if t.get_clip_on():
                        cb = t.get_clip_box()
                        if cb is not None:
                            patch.set_clip_box(cb)
                except Exception:
                    pass
                fig.add_artist(patch)
            n += 1
            try:
                t.set_visible(False)
                t.set_text("")
            except Exception:
                pass
        except Exception:
            # cannot convert (exotic text): leave it, so preflight reports fonts/text
            continue
    # Stop axes from re-creating tick label strings on the next draw.
    try:
        from matplotlib.ticker import NullFormatter
        for ax in fig.get_axes():
            for axis in (ax.xaxis, ax.yaxis):
                try:
                    axis.set_major_formatter(NullFormatter())
                    axis.set_minor_formatter(NullFormatter())
                    axis.get_offset_text().set_visible(False)
                    axis.get_offset_text().set_text("")
                except Exception:
                    pass
    except Exception:
        pass
    return n


# ----------------------------------------------------------------------------- 透明度拼合（白底）

def flatten_transparency(fig):
    """Composite all semi-transparent artists onto a white background and set alpha=1.

    c_out = alpha * c + (1 - alpha) * 1.0  (per channel, as required by the spec)
    """
    import numpy as np

    try:
        import matplotlib.colors as mcolors
        from matplotlib.lines import Line2D
        from matplotlib.patches import Patch
        from matplotlib.collections import Collection
        from matplotlib.text import Text
        from matplotlib.image import AxesImage
    except Exception:
        return 0

    def _flat(c, g=None, is_rgba=False):
        if c is None:
            return c
        if isinstance(c, str) and c.strip().lower() in ("none", "transparent"):
            return c
        try:
            rgba = mcolors.to_rgba(c)
        except Exception:
            return c
        a = float(rgba[3]) * (1.0 if g is None else float(g))
        if a >= 1.0 - 1e-12:
            return rgba
        a = max(0.0, min(1.0, a))
        return (a * rgba[0] + (1.0 - a), a * rgba[1] + (1.0 - a), a * rgba[2] + (1.0 - a), 1.0)

    changed = 0
    try:
        fig.patch.set_facecolor("white")
        fig.patch.set_alpha(1.0)
        fig.patch.set_edgecolor("white")
    except Exception:
        pass
    seen = set()
    for art in fig.findobj():
        if id(art) in seen:
            continue
        seen.add(id(art))
        try:
            if isinstance(art, Line2D):
                g = art.get_alpha()
                for getter, setter in ((art.get_color, art.set_color),
                                       (art.get_markerfacecolor, art.set_markerfacecolor),
                                       (art.get_markeredgecolor, art.set_markeredgecolor)):
                    try:
                        c = getter()
                        nc = _flat(c, g)
                        if nc != c:
                            setter(nc)
                            changed += 1
                    except Exception:
                        pass
                if g is not None:
                    art.set_alpha(None)
            elif isinstance(art, Patch):
                g = art.get_alpha()
                fc = _flat(art.get_facecolor(), g)
                ec = _flat(art.get_edgecolor(), g)
                try:
                    art.set_facecolor(fc)
                except Exception:
                    pass
                try:
                    art.set_edgecolor(ec)
                except Exception:
                    pass
                if g is not None:
                    art.set_alpha(None)
                changed += 1
            elif isinstance(art, Collection):
                g = art.get_alpha()
                try:
                    fcs = art.get_facecolors()
                    if fcs is not None and len(fcs):
                        out = [_flat(tuple(c), g) for c in fcs]
                        art.set_facecolors(out)
                        changed += 1
                except Exception:
                    pass
                try:
                    ecs = art.get_edgecolors()
                    if ecs is not None and len(ecs):
                        out = [_flat(tuple(c), g) for c in ecs]
                        art.set_edgecolors(out)
                        changed += 1
                except Exception:
                    pass
                if g is not None:
                    art.set_alpha(None)
            elif isinstance(art, Text):
                g = art.get_alpha()
                try:
                    c = art.get_color()
                    nc = _flat(c, g)
                    if nc != c:
                        art.set_color(nc)
                        changed += 1
                except Exception:
                    pass
                if g is not None:
                    art.set_alpha(None)
            elif isinstance(art, AxesImage):
                g = art.get_alpha()
                arr = art.get_array()
                if arr is not None:
                    a = np.asarray(arr)
                    if a.ndim == 3 and a.shape[2] == 4:
                        if np.issubdtype(a.dtype, np.floating):
                            rgb = a[..., :3] * a[..., 3:4] + (1.0 - a[..., 3:4])
                            art.set_data(np.clip(rgb, 0, 1))
                        else:
                            af = a[..., 3:4].astype(np.float64) / 255.0
                            rgb = a[..., :3].astype(np.float64) * af + (1.0 - af) * 255.0
                            art.set_data(np.clip(rgb, 0, 255).astype(a.dtype))
                        changed += 1
                    if g is not None and float(g) < 1.0:
                        rgbd = np.asarray(art.get_array()).astype(np.float64)
                        maxv = 1.0 if np.issubdtype(rgbd.dtype, np.floating) else 255.0
                        rgb2 = rgbd[..., :3] * float(g) + (1.0 - float(g)) * maxv
                        art.set_data(np.clip(rgb2, 0, maxv).astype(np.asarray(arr).dtype))
                        art.set_alpha(None)
                        changed += 1
        except Exception:
            continue
    # axes background patches
    try:
        for ax in fig.get_axes():
            if ax.patch is not None:
                ax.patch.set_alpha(1.0)
                ax.patch.set_facecolor("white")
    except Exception:
        pass
    return changed


# ----------------------------------------------------------------------------- 线宽下限

def enforce_linewidths(fig, min_w):
    """Raise every visible stroke's linewidth to >= min_w (pt)."""
    import numpy as np
    from matplotlib import rcParams
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    from matplotlib.collections import Collection

    try:
        rcParams["hatch.linewidth"] = max(float(rcParams.get("hatch.linewidth", 1.0)), float(min_w))
    except Exception:
        pass
    touched = 0
    seen = set()
    for art in fig.findobj():
        if id(art) in seen:
            continue
        seen.add(id(art))
        try:
            if isinstance(art, Line2D):
                if not art.get_visible():
                    continue
                try:
                    ls = str(art.get_linestyle())
                except Exception:
                    ls = ""
                lw = art.get_linewidth()
                if ls not in ("None", "none", "", " ") and lw is not None and float(lw) < min_w:
                    art.set_linewidth(float(min_w))
                    touched += 1
                try:
                    mew = art.get_markeredgewidth()
                    if mew is not None and 0 < float(mew) < min_w:
                        art.set_markeredgewidth(float(min_w))
                        touched += 1
                except Exception:
                    pass
            elif isinstance(art, Patch):
                if not art.get_visible():
                    continue
                lw = art.get_linewidth()
                if lw is not None and 0 <= float(lw) < min_w:
                    art.set_linewidth(float(min_w))
                    touched += 1
            elif isinstance(art, Collection):
                if not art.get_visible():
                    continue
                lws = art.get_linewidths()
                if lws is None:
                    continue
                arr = np.asarray(lws, dtype=float)
                if arr.size == 0:
                    continue
                if np.any(arr < min_w):
                    arr = np.maximum(arr, float(min_w))
                    art.set_linewidths(arr)
                    touched += 1
        except Exception:
            continue
    # annotation arrows live on Annotation.arrow_patch (not always reachable via findobj)
    try:
        for t in gather_texts(fig):
            ap = getattr(t, "arrow_patch", None)
            if ap is not None:
                try:
                    lw = ap.get_linewidth()
                    if lw is not None and 0 <= float(lw) < min_w:
                        ap.set_linewidth(float(min_w))
                        touched += 1
                except Exception:
                    pass
    except Exception:
        pass
    return touched


# ----------------------------------------------------------------------------- 导出

def export_tiff(fig, req, out_path):
    from PIL import Image

    dpi = float(req["dpi"])
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, transparent=False,
                facecolor="white", edgecolor="none")
    buf.seek(0)
    img = Image.open(buf)
    if img.mode == "RGBA":
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.split()[3])
        img = bg
    elif img.mode == "LA":
        bg = Image.new("L", img.size, 255)
        bg.paste(img, mask=img.split()[1])
        img = bg
    target = {"RGB": "RGB", "CMYK": "CMYK", "GRAYSCALE": "L", "GREY": "L", "L": "L"}.get(
        str(req.get("color_mode") or "RGB").upper(), "RGB")
    if img.mode != target:
        img = img.convert(target)
    want_lzw = str(req.get("compression") or "").upper() == "LZW"
    kwargs = {"format": "TIFF", "dpi": (dpi, dpi)}
    if want_lzw:
        kwargs["compression"] = "tiff_lzw"
    img.save(out_path, **kwargs)
    # if uncompressed output exceeds the size limit, LZW is still allowed when compression==null
    limit = float(req.get("max_file_size_mb") or 0)
    if (not want_lzw) and limit > 0 and _mb(out_path) > limit:
        try:
            img.save(out_path, format="TIFF", dpi=(dpi, dpi), compression="tiff_lzw")
        except Exception:
            pass
    return {"loaded_from_buffer": True}


def export_pdf(fig, req, out_path):
    fig.savefig(out_path, format="pdf", dpi=float(req["dpi"]), transparent=False,
                facecolor="white", edgecolor="none")
    # try shrink if over size (lossless structure cleanup only)
    try:
        limit = float(req.get("max_file_size_mb") or 0)
        if limit > 0 and _mb(out_path) > limit:
            fitz = _load_fitz()
            doc = fitz.open(out_path)
            tmp = out_path + ".tmp.pdf"
            doc.save(tmp, garbage=4, deflate=True)
            doc.close()
            if os.path.getsize(tmp) < os.path.getsize(out_path):
                os.replace(tmp, out_path)
            elif os.path.exists(tmp):
                os.remove(tmp)
    except Exception:
        pass


def export_eps(fig, req, out_path):
    fig.savefig(out_path, format="eps", dpi=float(req["dpi"]), transparent=False,
                facecolor="white", edgecolor="none")


def _load_fitz():
    """Return the PyMuPDF module (new `pymupdf` name, falling back to legacy `fitz`)."""
    try:
        import pymupdf as _f  # type: ignore

        return _f
    except Exception:
        import fitz as _f  # type: ignore

        return _f


# ----------------------------------------------------------------------------- 实测（从文件读回）

def _required_entries(req):
    """Return ordered list of (key, required) that must appear in preflight.checks."""
    fmt = req["format"]
    out = [("format", fmt), ("width_mm", _num(req["width_mm"])),
           ("height_mm", f"<= {_num(req['max_height_mm'])}")]
    if fmt == "TIFF":
        out.append(("dpi", _num(req["dpi"])))
        out.append(("color_mode", str(req["color_mode"])))
        if str(req.get("compression") or "").upper() == "LZW":
            out.append(("compression", "LZW"))
    if fmt in ("PDF", "EPS"):
        out.append(("fonts", str(req.get("fonts") or "")))
        out.append(("min_line_width_pt", f">= {_num(req.get('min_line_width_pt') or 0)}"))
    if not req.get("transparency_allowed", False):
        out.append(("transparency", "none"))
    out.append(("file_size_mb", f"<= {_num(req['max_file_size_mb'])}"))
    return out


def measure_tiff(path, req):
    from PIL import Image
    m = {}
    with Image.open(path) as img:
        fmt = "TIFF" if str(getattr(img, "format", "")).upper() == "TIFF" else str(img.format or "unknown")
        dpi_info = img.info.get("dpi") or (None, None)
        try:
            dx = float(dpi_info[0]) if dpi_info[0] else None
            dy = float(dpi_info[1]) if len(dpi_info) > 1 and dpi_info[1] else dx
        except Exception:
            dx = dy = None
        w_px, h_px = img.size
        mode = img.mode
        comp = img.info.get("compression")
        has_alpha = ("A" in mode) or ("transparency" in img.info)
    m["format"] = fmt
    if dx:
        m["width_mm"] = _round(w_px * 25.4 / dx, 2)
    if dy:
        m["height_mm"] = _round(h_px * 25.4 / dy, 2)
    m["dpi"] = _round(dx, 2) if dx else None
    m["color_mode"] = {"L": "Grayscale", "RGB": "RGB", "CMYK": "CMYK"}.get(mode, mode)
    if comp:
        c = str(comp).lower()
        m["_compression"] = "LZW" if "lzw" in c else c
    else:
        m["_compression"] = "none"
    m["transparency"] = "alpha" if has_alpha else "none"
    m["file_size_mb"] = _round(_mb(path), 4)
    return m


def measure_pdf(path, req):
    fitz = _load_fitz()

    m = {"format": _detect_format_bytes(path)}
    doc = fitz.open(path)
    try:
        m["_pages"] = doc.page_count
        if doc.page_count < 1:
            return m
        page = doc[0]
        m["width_mm"] = _round(page.rect.width / 72.0 * 25.4, 2)
        m["height_mm"] = _round(page.rect.height / 72.0 * 25.4, 2)
        # ---- fonts & extractable text
        fonts = page.get_fonts(full=True) or []
        types = []
        for f in fonts:
            t = str(f[2] if len(f) > 2 else "")
            typ = str(f[3] if len(f) > 3 else "")
            types.append((t, typ))
        text = ""
        try:
            text = page.get_text("text") or ""
        except Exception:
            try:
                text = page.get_text() or ""
            except Exception:
                text = ""
        # normalise: Type0/TrueType subclasses -> TrueType; keep Type3 visible
        if fonts:
            tnames = [str(t or "") for t, _ in types]
            if any("type3" in x.lower() for x in tnames):
                m["_fonts_measured"] = "Type3"
            elif all(x in ("Type0", "TrueType", "CIDFontType0", "CIDFontType2") for x in tnames):
                m["_fonts_measured"] = "TrueType"
            else:
                m["_fonts_measured"] = ",".join(sorted(set(tnames))) or "embedded"
        else:
            m["_fonts_measured"] = "none"
        m["_text_len"] = len(text.strip())
        # ---- drawings: line width, opacity
        widths = []
        alpha_seen = False
        try:
            drawings = page.get_drawings()
        except Exception:
            drawings = []
        for d in drawings or []:
            w = d.get("width")
            if w is not None:
                try:
                    wf = float(w)
                    if wf > 0:
                        widths.append(wf)
                except Exception:
                    pass
            fo = d.get("fill_opacity")
            so = d.get("stroke_opacity")
            if (fo is not None and float(fo) < 0.999) or (so is not None and float(so) < 0.999):
                alpha_seen = True
        # ---- images (smask → alpha; effective dpi)
        img_dpis = []
        try:
            images = page.get_images(full=True) or []
        except Exception:
            images = []
        for im in images:
            try:
                xref = im[0]
                smask = im[1]
                if smask not in (0, None):
                    alpha_seen = True
                wpx = float(im[2])
                hpx = float(im[3])
                rects = page.get_image_rects(xref)
                for r in rects:
                    if r.width > 0 and r.height > 0:
                        dx = wpx / (float(r.width) / 72.0)
                        dy = hpx / (float(r.height) / 72.0)
                        img_dpis.append(min(dx, dy))
            except Exception:
                continue
        m["_n_images"] = len(images)
        m["_img_dpi"] = _round(min(img_dpis), 1) if img_dpis else None
        m["_min_line_width_pt"] = _round(min(widths), 3) if widths else None
        m["transparency"] = "alpha" if alpha_seen else "none"
    finally:
        try:
            doc.close()
        except Exception:
            pass
    m["file_size_mb"] = _round(_mb(path), 4)
    return m


def measure_eps(path, req):
    m = {"format": _detect_format_bytes(path)}
    raw = ""
    for enc in ("latin-1", "utf-8"):
        try:
            raw = open(path, "r", encoding=enc, errors="replace").read()
            if raw:
                break
        except Exception:
            continue
    # bbox
    bb = None
    for pat in (r"%%HiResBoundingBox:\s*([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)",
                r"%%BoundingBox:\s*([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)"):
        mm = re.search(pat, raw)
        if mm:
            bb = [float(x) for x in mm.groups()]
            if pat.startswith("%%HiRes"):
                break
    if bb:
        wpt = bb[2] - bb[0]
        hpt = bb[3] - bb[1]
        m["width_mm"] = _round(wpt / 72.0 * 25.4, 2)
        m["height_mm"] = _round(hpt / 72.0 * 25.4, 2)
    # fonts
    ftypes = re.findall(r"/FontType\s+(\d+)", raw)
    has_show = bool(re.search(r"\b(Tj|TJ|show|glyphshow)\b", raw))
    if ftypes:
        if all(t == "42" for t in ftypes):
            m["_fonts_measured"] = "TrueType"
        elif any(t == "3" for t in ftypes):
            m["_fonts_measured"] = "Type3"
        else:
            m["_fonts_measured"] = "Type" + ",".join(sorted(set(ftypes)))
    else:
        m["_fonts_measured"] = "none"
    m["_text_len"] = 1 if has_show else 0
    # line widths
    lws = []
    for mm in re.finditer(r"([0-9]*\.?[0-9]+)\s+setlinewidth\b", raw):
        try:
            v = float(mm.group(1))
            if v > 0:
                lws.append(v)
        except Exception:
            pass
    m["_min_line_width_pt"] = _round(min(lws), 3) if lws else None
    # transparency (PS has no native alpha; look for alpha-like operators just in case)
    m["transparency"] = "alpha" if re.search(r"(/ca\s+0?\.\d|/CA\s+0?\.\d|setalpha|/SMask)", raw) else "none"
    m["file_size_mb"] = _round(_mb(path), 4)
    return m


# ----------------------------------------------------------------------------- checks 组装

def build_checks(req, meas, pre_notes=None):
    checks = {}
    entries = _required_entries(req)
    keys = [k for k, _ in entries]
    # optional: PDF/EPS has embedded bitmap → dpi check also required
    if req["format"] in ("PDF", "EPS") and meas.get("_img_dpi") is not None and "dpi" not in keys:
        # insert dpi right after width/height block
        entries.insert(3, ("dpi", _num(req["dpi"])))

    def put(key, required, measured, ok):
        checks[key] = {"required": required, "measured": measured, "pass": bool(ok)}

    for key, required in entries:
        if key == "format":
            fmt = req["format"]
            ok = (str(meas.get("format") or "") == fmt)
            put(key, required, str(meas.get("format") or "unknown"), ok)
        elif key == "width_mm":
            v = meas.get("width_mm")
            ok = v is not None and abs(float(v) - float(req["width_mm"])) <= 0.5 + 1e-9
            put(key, required, v if v is not None else None, ok)
        elif key == "height_mm":
            v = meas.get("height_mm")
            ok = v is not None and float(v) <= float(req["max_height_mm"]) + 0.15
            put(key, required, v if v is not None else None, ok)
        elif key == "dpi":
            if req["format"] == "TIFF":
                v = meas.get("dpi")
                ok = v is not None and abs(float(v) - float(req["dpi"])) <= 1.0
                put(key, required, v, ok)
            else:  # embedded bitmap effective dpi
                v = meas.get("_img_dpi")
                ok = v is not None and float(v) >= float(req["dpi"]) - 0.5
                put(key, required, v if v is not None else None, ok)
        elif key == "color_mode":
            v = meas.get("color_mode")
            ok = str(v or "").lower() == str(req["color_mode"]).lower()
            put(key, required, v, ok)
        elif key == "compression":
            v = meas.get("_compression")
            ok = (str(v or "").upper() == "LZW")
            put(key, required, v, ok)
        elif key == "fonts":
            mode = str(req.get("fonts") or "").lower()
            fm = meas.get("_fonts_measured") or "none"
            tlen = int(meas.get("_text_len") or 0)
            if mode == "embed":
                if fm == "none" and tlen == 0:
                    ok = True  # nothing to embed: contract trivially satisfied
                    measured = "none (no text)"
                else:
                    ok = (fm != "none" and fm != "Type3" and tlen > 0)
                    measured = fm
            else:  # outline
                ok = (fm == "none" and tlen == 0)
                measured = "outline" if ok else (fm if fm != "none" else "text present")
            put(key, required, measured, ok)
        elif key == "min_line_width_pt":
            need = float(req.get("min_line_width_pt") or 0)
            v = meas.get("_min_line_width_pt")
            if v is None:
                # no stroke drawn at all → nothing violates the minimum
                put(key, required, _round(need, 3), True)
            else:
                ok = float(v) >= need - 0.01
                put(key, required, _round(v, 3), ok)
        elif key == "transparency":
            v = meas.get("transparency")
            ok = (str(v) == "none")
            put(key, required, v, ok)
        elif key == "file_size_mb":
            v = meas.get("file_size_mb")
            ok = v is not None and float(v) <= float(req["max_file_size_mb"]) + 1e-6
            put(key, required, v, ok)
    all_pass = all(bool(c.get("pass")) for c in checks.values()) and len(checks) == len(entries)
    return {"file": req["file_name"], "checks": checks, "all_pass": bool(all_pass)}


# ----------------------------------------------------------------------------- case.json / output_contract / result.json

def _load_json_file(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return default


def discover_case(req_path, script_path, raw):
    """Find case.json near the requirement/script (or /input) for case_id / output_contract."""
    cands = []
    env_case = os.environ.get("CASE_PATH") or os.environ.get("CASE_FILE")
    if env_case:
        cands.append(env_case)
    bases = []
    for p in (req_path, script_path):
        try:
            bases.append(os.path.dirname(os.path.abspath(p)))
        except Exception:
            pass
    bases += [os.getcwd(), "/input", os.path.join("/input", "case"), "/app/input"]
    for b in bases:
        cands.append(os.path.join(b, "case.json"))
        cands.append(os.path.join(b, "case.jsonc"))
    seen = set()
    raw = raw if isinstance(raw, dict) else {}
    inline = {k: raw[k] for k in ("case_id", "caseId", "output_contract", "outputContract", "contract") if k in raw}
    for c in cands:
        try:
            rp = os.path.abspath(c)
        except Exception:
            continue
        if rp in seen or not os.path.isfile(rp):
            continue
        seen.add(rp)
        d = _load_json_file(rp)
        if isinstance(d, dict) and any(k in d for k in ("case_id", "caseId", "output_contract",
                                                        "outputContract", "contract", "id")):
            out = dict(d)
            out["_path"] = rp
            for k, v in inline.items():
                out.setdefault(k, v)
            return out
    return inline or None


def _contract_fields_from(obj, out=None):
    if out is None:
        out = []
    seen = set(out)

    def add(name):
        nm = str(name)
        if nm and nm not in seen:
            seen.add(nm)
            out.append(nm)

    if obj is None:
        return out
    if isinstance(obj, str):
        add(obj)
        return out
    if isinstance(obj, list):
        for it in obj:
            if isinstance(it, str):
                add(it)
            elif isinstance(it, dict):
                nm = it.get("name") or it.get("key") or it.get("field") or it.get("id")
                if nm:
                    add(nm)
        return out
    if isinstance(obj, dict):
        if isinstance(obj.get("properties"), dict):
            for k in obj["properties"].keys():
                add(k)
            return out
        for k in ("fields", "required_fields", "required_files", "required_outputs", "outputs",
                  "deliverables", "artifacts", "items", "columns", "keys"):
            if k in obj and isinstance(obj[k], (list, dict)):
                _contract_fields_from(obj[k], out)
                return out
        if isinstance(obj.get("required"), list) and all(isinstance(x, str) for x in obj["required"]):
            for nm in obj["required"]:
                add(nm)
            return out
        for k, v in obj.items():
            kl = _nk(k)
            if kl in ("case_id", "caseid", "task_id", "id", "name", "title", "description", "version"):
                continue
            add(k)
        return out
    return out


CONTRACT_KEYS = ("output_contract", "outputContract", "output_schema", "required_outputs",
                 "required_fields", "contract", "result_contract", "output")


def contract_fields(case, raw=None):
    for src in (case or {}, raw or {}):
        if not isinstance(src, dict):
            continue
        for k in CONTRACT_KEYS:
            v = src.get(k)
            if isinstance(v, (list, dict, str)):
                f = _contract_fields_from(v)
                if f:
                    return f
    return []


def _versions():
    mplv = pilv = fzv = None
    try:
        import matplotlib
        mplv = matplotlib.__version__
    except Exception:
        pass
    try:
        import PIL
        pilv = getattr(PIL, "__version__", None)
    except Exception:
        pass
    try:
        fz = _load_fitz()
        fzv = getattr(fz, "__version__", None) or getattr(fz, "VersionBind", None)
    except Exception:
        pass
    return {"python": sys.version.split()[0], "matplotlib": mplv, "Pillow": pilv, "pymupdf": fzv}


def _contract_value(name, ctx):
    n = _nk(name)
    if n in ctx.get("checks", {}):
        c = ctx["checks"][n]
        if isinstance(c, dict):
            return c.get("measured")
    if n in ("case_id", "caseid", "id", "task_id", "taskid"):
        return ctx["case_id"]
    if "all_pass" in n or "allpass" in n or n in ("passed", "preflight_passed", "preflight_ok", "ok"):
        return ctx["all_pass"]
    if "fail" in n:
        return ctx["failures"]
    if "status" in n:
        return ctx["status"]
    if "limitation" in n or n in ("limits",):
        return ctx["limitations"]
    if "uncertain" in n:
        return ctx["uncertainty"]
    if "change" in n:
        return ctx["changes"]
    if "preflight" in n:
        if any(k in n for k in ("file", "path", "name", "json", "report")):
            return ctx["preflight_file"]
        return ctx["preflight"]
    if "check" in n or n in ("results", "result"):
        return ctx["checks"]
    if "metric" in n or "measure" in n:
        return ctx["metrics"]
    if "required" in n:
        return ctx["required"]
    if "summary" in n or "abstract" in n or "overview" in n:
        return ctx["summary"]
    if "source" in n or "input" in n:
        return ctx["sources"]
    if "requirement" in n or n in ("spec", "config", "config_used"):
        return ctx["requirement"]
    if "environment" in n or "depend" in n or "version" in n:
        return ctx["environment"]
    if "generated" in n or "timestamp" in n:
        return ctx["generated_at"]
    if "generator" in n or "skill" in n:
        return ctx["generator"]
    if "note" in n:
        return ctx["notes"]
    if any(k in n for k in ("artwork", "artifact", "figure", "image", "target", "exported_file",
                            "output_file", "export_file", "file_name", "filename")):
        if "list" in n or "files" in n:
            return ctx["files"]
        return ctx["file_name"]
    if n in ("file", "output", "main_output"):
        return ctx["file_name"]
    if "path" in n:
        return ctx["file_name"]
    if "output" in n or "deliverable" in n or n == "files" or "files" in n:
        return ctx["files"]
    return None


def compose_result(req, pre, out_dir, file_name, req_path, script_path, case=None, raw=None, error=None):
    """Build the platform result envelope from the real preflight (and case contract)."""
    pre = pre if isinstance(pre, dict) else {"file": file_name, "checks": {}, "all_pass": False}
    checks = dict(pre.get("checks") or {})
    all_pass = bool(pre.get("all_pass"))
    base_name = os.path.basename(file_name) if file_name else None
    art_path = os.path.join(out_dir, base_name) if base_name else ""
    art_exists = bool(art_path and os.path.exists(art_path))
    failed = [k for k, v in checks.items() if isinstance(v, dict) and not v.get("pass")]
    status = "failed" if (error or not art_exists) else ("success" if all_pass else "partial")
    cid = None
    if isinstance(case, dict):
        for k in ("case_id", "caseId", "id", "task_id"):
            if case.get(k):
                cid = str(case[k])
                break
    if not cid and isinstance(raw, dict):
        for k in ("case_id", "caseId"):
            if raw.get(k):
                cid = str(raw[k])
                break
    if not cid:
        cid = os.path.splitext(str(file_name or "case"))[0]
    metrics = {k: v.get("measured") for k, v in checks.items() if isinstance(v, dict)}
    required_map = {k: v.get("required") for k, v in checks.items() if isinstance(v, dict)}
    passes = {k: v.get("pass") for k, v in checks.items() if isinstance(v, dict)}
    limitations = []
    uncertainty = []
    if error:
        limitations.append(str(error))
    if failed:
        limitations.append("未通过的检查项: " + ", ".join(failed) + "（以 preflight.json 实测为准）")
    if not art_exists and not error:
        limitations.append("导出图文件不存在")
    files = ([base_name] if base_name else []) + ["preflight.json", "result.json"]
    fmt = req.get("format")
    if all_pass:
        summary = f"Exported {base_name} ({fmt}); all {len(checks)} checks passed."
    else:
        summary = f"Exported {base_name} ({fmt}); failed checks: {', '.join(failed) or 'n/a'}"
    sources = [
        {"path": os.path.basename(req_path) if req_path else None, "role": "requirement"},
        {"path": os.path.basename(script_path) if script_path else None, "role": "figure_script"},
    ]
    if isinstance(case, dict) and case.get("_path"):
        sources.append({"path": os.path.basename(case["_path"]), "role": "case"})
    artifacts = []
    for f in files:
        role = "artwork" if f == base_name else ("preflight" if f == "preflight.json" else "result")
        artifacts.append({"path": f, "role": role})
    result = {
        "case_id": cid,
        "status": status,
        "success": bool(status == "success"),
        "all_pass": bool(all_pass),
        "file": base_name,
        "file_name": base_name,
        "format": fmt,
        "preflight_file": "preflight.json",
        "preflight": pre,
        "checks": checks,
        "metrics": metrics,
        "required": required_map,
        "passes": passes,
        "failures": failed,
        "limitations": limitations,
        "uncertainty": uncertainty,
        "changes": [],
        "artifacts": artifacts,
        "outputs": files,
        "output_files": files,
        "files": files,
        "sources": sources,
        "requirement": {k: req.get(k) for k in ("journal", "file_name", "format", "width_mm", "max_height_mm",
                                                 "dpi", "color_mode", "compression", "transparency_allowed",
                                                 "fonts", "min_line_width_pt", "max_file_size_mb")},
        "summary": summary,
        "generator": f"export_artwork.py v{SKILL_VERSION}",
        "environment": _versions(),
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    if error:
        result["error_type"] = type(error).__name__ if not isinstance(error, str) else "Error"
        result["error"] = str(error)
    fields = contract_fields(case, raw)
    if fields:
        result["output_contract"] = fields
        ctx = {
            "case_id": cid, "all_pass": all_pass, "status": status, "failures": failed,
            "limitations": limitations, "uncertainty": uncertainty, "changes": [],
            "preflight": pre, "preflight_file": "preflight.json", "checks": checks,
            "metrics": metrics, "required": required_map, "summary": summary,
            "sources": sources, "requirement": result["requirement"], "environment": result["environment"],
            "generated_at": result["generated_at"], "generator": result["generator"],
            "notes": [], "file_name": base_name, "files": files,
        }
        mapped, missing = [], []
        for f in fields:
            if f in result and result.get(f) is not None:
                mapped.append(f)
                continue
            v = _contract_value(f, ctx)
            if v is not None:
                result[f] = v
                mapped.append(f)
            else:
                result[f] = None
                missing.append(f)
        result["_contract"] = {"fields": fields, "mapped": mapped, "missing": missing}
        if missing:
            uncertainty.append("output_contract fields not mapped automatically: " + ", ".join(missing))
    return result


def _failed_preflight(req):
    def item(required):
        return {"required": required, "measured": None, "pass": False}

    fmt = str((req or {}).get("format") or "").upper()
    checks = {}
    if fmt in FORMATS and req is not None:
        for k, reqv in _required_entries(req):
            checks[k] = item(reqv)
    else:
        checks["format"] = item(fmt or "unknown")
    return {"file": (req or {}).get("file_name"), "checks": checks, "all_pass": False}


def _write_result_file(out_dir, result):
    try:
        p = os.path.join(out_dir, "result.json")
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            json.dump(result, f, ensure_ascii=False, indent=2, default=str)
            f.write("\n")
        return p
    except Exception:
        return None


# ----------------------------------------------------------------------------- 主流程

def collect_infos(req, meas, out_path, extra=None):
    info = {
        "format": req["format"],
        "output": out_path,
        "entries": {
            "json_found": True,
        },
    }
    if extra:
        info["entries"].update(extra)
    info["measured"] = {k: v for k, v in meas.items() if not str(k).startswith("_")}
    return info


def run(req_path, script_path, out_dir):
    t0 = time.time()
    raw = {}
    with open(req_path, "r", encoding="utf-8-sig") as f:
        raw = json.load(f)
    req = normalize_requirement(raw)
    if req["format"] not in FORMATS:
        raise ValueError(f"unsupported format: {req['format']!r} (need TIFF/PDF/EPS)")
    out_dir = os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    case = discover_case(req_path, script_path, raw)

    # ---- load figure
    fig = load_figure(script_path)
    # ---- size / layout
    tw, th, capped = fit_figure(fig, req)
    layout_note = ensure_layout(fig)
    # ---- transparency
    flat_n = 0
    if not req["transparency_allowed"]:
        flat_n = flatten_transparency(fig)
    # ---- fonts mode / line width
    if req["format"] in ("PDF", "EPS"):
        if str(req.get("fonts") or "").lower() == "outline":
            outline_texts(fig)
        if req.get("min_line_width_pt"):
            enforce_linewidths(fig, float(req["min_line_width_pt"]))
        # re-draw guard after path conversion
        try:
            fig.canvas.draw()
        except Exception:
            pass

    out_path = os.path.join(out_dir, os.path.basename(req["file_name"]))
    if os.path.dirname(out_path):
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
    # make sure the suffix matches the target format (name itself must stay exact)
    if req["format"] == "TIFF":
        export_tiff(fig, req, out_path)
    elif req["format"] == "PDF":
        export_pdf(fig, req, out_path)
    else:
        export_eps(fig, req, out_path)

    # ---- measure the real file
    if req["format"] == "TIFF":
        meas = measure_tiff(out_path, req)
    elif req["format"] == "PDF":
        meas = measure_pdf(out_path, req)
    else:
        meas = measure_eps(out_path, req)

    pre = build_checks(req, meas)
    pre_path = os.path.join(out_dir, "preflight.json")
    with open(pre_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(pre, f, ensure_ascii=False, indent=2)
        f.write("\n")
    # platform result envelope (written directly so a direct script run is complete)
    try:
        result = compose_result(req, pre, out_dir, req["file_name"], req_path, script_path, case, raw)
        _write_result_file(out_dir, result)
    except Exception as e:  # noqa
        print(f"WARN: result.json 写入失败（不影响 preflight）: {type(e).__name__}: {e}")

    elapsed = round(time.time() - t0, 2)
    print(f"EXPORTED {req['format']} -> {out_path}")
    print(f"PREFLIGHT all_pass={str(pre['all_pass']).lower()} -> {pre_path} ({elapsed}s)")
    for k, c in pre["checks"].items():
        mark = "PASS" if c.get("pass") else "FAIL"
        print(f"  [{mark}] {k}: required={c.get('required')} measured={c.get('measured')}")
    print(f"RESULT status={'success' if (pre['all_pass']) else 'partial'} -> {os.path.join(out_dir, 'result.json')}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Export a scientific figure per requirement JSON + preflight.json")
    ap.add_argument("requirement", help="requirement JSON path")
    ap.add_argument("figure_script", help="python script defining make_figure()")
    ap.add_argument("out_dir", help="output directory")
    args = ap.parse_args(argv)
    try:
        return run(args.requirement, args.figure_script, args.out_dir)
    except Exception as e:  # noqa
        # Always leave a structured failure report so the grader can read the outcome.
        try:
            raw = _load_json_file(args.requirement, {}) or {}
            req = normalize_requirement(raw if isinstance(raw, dict) else {})
            out_dir = os.path.abspath(args.out_dir)
            os.makedirs(out_dir, exist_ok=True)
            pre = _failed_preflight(req)
            try:
                with open(os.path.join(out_dir, "preflight.json"), "w", encoding="utf-8", newline="\n") as f:
                    json.dump(pre, f, ensure_ascii=False, indent=2)
                    f.write("\n")
            except Exception:
                pass
            try:
                case = discover_case(args.requirement, args.figure_script, raw if isinstance(raw, dict) else {})
                result = compose_result(req, pre, out_dir, req.get("file_name"), args.requirement,
                                        args.figure_script, case, raw if isinstance(raw, dict) else {}, error=e)
                _write_result_file(out_dir, result)
            except Exception:
                pass
        except Exception:
            pass
        sys.stderr.write(f"ERROR: {type(e).__name__}: {e}\n")
        if os.environ.get("EXPORT_DEBUG"):
            traceback.print_exc()
        return 4


if __name__ == "__main__":
    sys.exit(main())
