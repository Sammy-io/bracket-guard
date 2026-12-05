"""Build docs/technical-description.pdf (max 2 A4 pages) from docs/technical-description.md.

    pip install markdown
    python docs/build_pdf.py            # writes docs/technical-description.html
    npx playwright pdf ... or any browser: open the HTML and "Print to PDF" (A4, margins default)

The team's PDF is printed with headless Chromium (see print_pdf.js); the HTML is the single source.
"""
from pathlib import Path

import markdown

HERE = Path(__file__).resolve().parent
CSS = """
@page { size: A4; margin: 12mm 13mm; }
body { font-family: 'Segoe UI', 'Helvetica Neue', Arial, sans-serif; font-size: 9.3pt; line-height: 1.34;
       color: #1d2330; }
h1 { font-size: 15pt; color: #145090; margin: 0 0 3pt; }
h2 { font-size: 11pt; color: #145090; margin: 7pt 0 2pt; border-bottom: 1px solid #c9d6e8; padding-bottom: 1pt; }
p { margin: 2pt 0 3pt; }
ul, ol { margin: 2pt 0 3pt; padding-left: 15pt; }
li { margin: 0.5pt 0; }
table { border-collapse: collapse; width: 100%; margin: 3pt 0; font-size: 8.8pt; }
th, td { border: 1px solid #c9d6e8; padding: 1.5pt 4pt; text-align: left; vertical-align: top; }
th { background: #eef3fa; }
code { font-family: Consolas, 'Courier New', monospace; font-size: 7.9pt; background: #f2f4f7; padding: 0 2px; }
strong { color: #0d2c55; }
"""


def build() -> Path:
    md = (HERE / "technical-description.md").read_text(encoding="utf-8")
    body = markdown.markdown(md, extensions=["tables"])
    html = f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>Bracket Guard - technical description</title>" \
           f"<style>{CSS}</style></head><body>{body}</body></html>"
    out = HERE / "technical-description.html"
    out.write_text(html, encoding="utf-8")
    return out


if __name__ == "__main__":
    print(build())
