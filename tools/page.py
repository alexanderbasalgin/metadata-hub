"""Собирает docs/stage1.html из описания этапа и SVG-диаграмм (режим страницы)."""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "docs" / "diagrams"
svg = lambda n: (D / f"{n}.page.svg").read_text(encoding="utf-8")
html = (ROOT / "tools" / "stage1.template.html").read_text(encoding="utf-8")
for n in ("er-meta", "er-templates", "functional"):
    html = html.replace("{{" + n + "}}", svg(n))
(ROOT / "docs" / "stage1.html").write_text(html, encoding="utf-8")
print(len(html))
