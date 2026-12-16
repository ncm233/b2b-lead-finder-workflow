"""Inline static/app.css and static/app.js into a single static/index.html for 1-request loading."""

from pathlib import Path

root = Path(__file__).resolve().parent
css = (root / "static" / "app.css").read_text(encoding="utf-8")
js = (root / "static" / "app.js").read_text(encoding="utf-8")

html = (
    '<!DOCTYPE html>\n<html lang="zh-CN">\n<head>\n'
    '  <meta charset="UTF-8" />\n'
    '  <meta name="viewport" content="width=device-width, initial-scale=1.0" />\n'
    '  <title>LeadFinder · Apollo Style B2B 智能获客工作台</title>\n'
    f"  <style>{css}</style>\n"
    "</head>\n<body>\n"
    '  <div id="root"></div>\n'
    f"  <script>{js}</script>\n"
    "</body>\n</html>\n"
)
(root / "static" / "index.html").write_text(html, encoding="utf-8")
print(f"Inlined static/index.html ({len(html)} bytes)")
