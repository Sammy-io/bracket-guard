"""Build the technical HTML with python docs/build_pdf.py.
Install Markdown separately. Print with node docs/print_pdf.js or use A4 with backgrounds.
"""
from pathlib import Path

import markdown

HERE = Path(__file__).resolve().parent
CSS = """
@page { size: A4; margin: 14mm 16mm; }
body { margin:0; font-family:'Segoe UI',Arial,sans-serif; color:#203830; font-size:10.4pt; line-height:1.42; }
.folio { color:#27634a; border-bottom:2px solid #27634a; padding-bottom:6pt; margin-bottom:11pt;
         font-size:8pt; font-weight:700; letter-spacing:.75pt; }
.folio span { float:right; color:#68776e; }
.next { break-before:page; }
h1 { font-size:24pt; letter-spacing:-.6pt; color:#154933; line-height:1.15; margin:0 0 7pt; }
h2 { font-size:13pt; line-height:1.2; margin:12pt 0 5pt; color:#1b5e43; }
p { margin:0 0 6pt; }
ol { padding-left:17pt; margin:0; }
li { padding-left:3pt; margin-bottom:6pt; }
li::marker { font-weight:bold; color:#946020; }
strong { color:#153f31; }
a { color:#176949; text-decoration:underline; }
table { border-collapse:collapse; width:100%; margin:5pt 0 8pt; font-size:9.8pt; line-height:1.35; }
th,td { padding:5pt 7pt; border-bottom:1px solid #ccd9d1; text-align:left; vertical-align:top; }
th:first-child,td:first-child { width:25%; font-weight:600; }
th { background:#1b5e43; color:white; }
tr:nth-child(even) { background:#f2f6f3; }
"""


def build() -> Path:
    md = (HERE / "technical-description.md").read_text(encoding="utf-8")
    body = markdown.markdown(md, extensions=["tables"])
    out = HERE / "technical-description.html"
    out.write_text(f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
                   f'<title>Bracket Guard | Technical description</title><style>{CSS}</style>'
                   f'</head><body>{body}</body></html>', encoding="utf-8")
    return out


if __name__ == "__main__":
    print(build())
