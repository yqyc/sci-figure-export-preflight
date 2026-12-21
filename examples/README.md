# examples — 合成演示（非评测案例）

这里的 `demo_fig.py` 是**自写的合成示例**，只用来演示调用方式，不是任何评测案例的答案或数据。
`demo_requirement_*.json` 展示三类要求：PDF 嵌入字体、PDF 转曲、TIFF（LZW）。

```bash
# 假设在 Skill 根目录
python3 export_artwork.py examples/demo_requirement_pdf.json examples/demo_fig.py /tmp/demo_pdf
python3 scripts/make_result.py --input examples/demo_requirement_pdf.json --out /tmp/demo_pdf
python3 scripts/selfcheck.py --out /tmp/demo_pdf --req examples/demo_requirement_pdf.json
```

实测（本地，Python 3.13 + matplotlib 3.11 + Pillow + pymupdf）：三类要求均 `all_pass=true`，单案例耗时约 2–4 秒。
