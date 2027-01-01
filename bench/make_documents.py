"""Builds the test documents: NIST's identity rules, laid out in two columns with a header and footer, printed to PDF.

Needs Chrome and a copy of github.com/usnistgov/800-63-3. Only needed if you want to rebuild the PDFs.
"""
import html, re, subprocess, sys
from pathlib import Path

import markdown

CSS = """@page{size:A4;margin:22mm 16mm;@top-center{content:"NIST SP 800-63-3 %s  DIGITAL IDENTITY GUIDELINES";font:8pt serif}@bottom-center{content:"Page " counter(page) " of " counter(pages);font:8pt serif}}
body{font:10pt 'Times New Roman',serif}main{column-count:2;column-gap:8mm;column-fill:auto;text-align:justify;hyphens:auto}img{display:none}table{width:100%%;font-size:8pt}"""
SECTIONS = {"63a": "sec4_ial sec5_proofing sec6_dc sec7_security sec8_privacy sec9_usability", "63b": "sec4_aal sec5_authenticators sec6_lifecycle sec7_session sec8_security sec9_privacy", "63c": "sec4_fal sec5_federation sec6_assertions sec7_presentation sec8_security sec9_privacy"}


def sentences(page: str) -> list[str]:
    out = []
    for block in re.findall(r"<(?:p|li)>(.*?)</(?:p|li)>", page, re.S):
        text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", block))).strip()
        out += [s.strip() for s in re.split(r"(?<=[a-z)]\.)\s+(?=[A-Z])", text) if 8 <= len(s.split()) <= 45 and s.strip().endswith(".") and '"' not in s and "“" not in s and "e.g" not in s and "i.e" not in s]
    return list(dict.fromkeys(out))


root, here = Path(sys.argv[1]), Path(__file__).parent
for name, files in SECTIONS.items():
    text = "\n\n".join(p.read_text() for f in files.split() if (p := root / f"sp800-{name}" / f"{f}.md").exists())
    text = re.sub(r"\[\[([^\]]+)\]\]\([^)]*\)", r"[\1]", text); body = markdown.markdown(text, extensions=["tables"])
    (here / f"{name}.html").write_text(f'<html lang="en"><meta charset="utf-8"><style>{CSS % name}</style><main>{body}</main></html>')
    subprocess.run(["google-chrome", "--headless", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={here / name}.pdf", (here / f"{name}.html").as_uri()], check=True, capture_output=True)
    (here / f"{name}.html").unlink(); (here / f"{name}.txt").write_text("\n".join(sentences(body)) + "\n"); print(name, len(sentences(body)), "sentences")
