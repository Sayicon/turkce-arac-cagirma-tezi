"""Markdown tez raporunu Pandoc + Chrome/Edge Headless ile temiz, Türkçe UTF-8 PDF'e dönüştürür.

Kullanım:
    python -X utf8 -m scripts.rapor_pdf --girdi Raporlar/04-final/Final-Raporu.md ^
        --cikti Raporlar/04-final/231307121_MustafaKeremÇekici_FinalRaporu.pdf
"""
import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path

CSS = """
@page {
  size: A4;
  margin: 22mm 20mm 22mm 20mm;
}
body {
  font-family: "Times New Roman", "Liberation Serif", Georgia, serif;
  font-size: 10.6pt;
  line-height: 1.48;
  color: #111111;
  max-width: 100%;
}
h1 {
  font-size: 16.5pt;
  font-weight: 700;
  text-align: center;
  color: #000000;
  margin-top: 0;
  margin-bottom: 6px;
}
p.altbaslik {
  font-size: 11.2pt;
  font-style: italic;
  font-weight: 400;
  text-align: center;
  color: #111111;
  margin-top: 0;
  margin-bottom: 14px;
  text-indent: 0 !important;
}
div.ustbilgi {
  text-align: center;
  font-size: 10.2pt;
  line-height: 1.45;
  color: #111111;
  margin-bottom: 18px;
}
h2 {
  font-size: 12.2pt;
  font-weight: 700;
  color: #000000;
  margin-top: 18px;
  margin-bottom: 7px;
  page-break-after: avoid;
}
h3 {
  font-size: 10.8pt;
  font-weight: 700;
  color: #000000;
  margin-top: 13px;
  margin-bottom: 5px;
  page-break-after: avoid;
}
p {
  text-align: justify;
  margin-top: 0;
  margin-bottom: 7px;
}
p + p {
  text-indent: 1.25em;
}
li {
  text-align: justify;
  margin-bottom: 3px;
}
ul, ol {
  margin-top: 4px;
  margin-bottom: 8px;
  padding-left: 20px;
}
hr {
  border: 0;
  border-top: 0.6pt solid #cccccc;
  margin: 14px 0;
}
table {
  width: 100%;
  border-collapse: collapse;
  margin: 10px 0 13px 0;
  font-size: 8.5pt;
  line-height: 1.32;
  page-break-inside: auto;
}
tr {
  page-break-inside: avoid;
  page-break-after: auto;
}
thead {
  display: table-header-group;
}
th {
  background-color: #f3f3f3;
  color: #000000;
  font-weight: 700;
  text-align: center;
  padding: 5px 5px;
  border: 0.6pt solid #777777;
}
td {
  padding: 4px 5px;
  border: 0.6pt solid #888888;
  vertical-align: top;
}
blockquote {
  border-left: 2pt solid #666666;
  padding: 4px 10px;
  margin: 8px 0;
  color: #222222;
  font-size: 9.8pt;
}
code {
  font-family: "Consolas", "Courier New", monospace;
  font-size: 8.6pt;
  background-color: #f5f5f5;
  padding: 0.5px 3px;
  border-radius: 2px;
}
pre {
  background-color: #f7f7f7;
  border: 0.6pt solid #cccccc;
  padding: 7px 9px;
  font-size: 8.4pt;
  overflow-x: auto;
  page-break-inside: avoid;
}
a {
  color: #111111;
  text-decoration: none;
}
.kaynaklar li {
  font-size: 9.5pt;
  text-align: left;
  margin-bottom: 4px;
}
"""


def _tarayici_bul() -> Path:
    for aday in (
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    ):
        if aday.exists():
            return aday
    raise FileNotFoundError("Chrome veya Edge bulunamadı")


def _pandoc_bul() -> Path:
    bul = shutil.which("pandoc")
    if bul:
        return Path(bul)
    aday = Path.home() / "AppData/Local/Pandoc/pandoc.exe"
    if aday.exists():
        return aday
    raise FileNotFoundError("pandoc.exe bulunamadı")


def uret(girdi_md: Path, cikti_pdf: Path, *, baslik: str = "Bitirme Tezi Final Raporu") -> Path:
    if not girdi_md.exists():
        raise FileNotFoundError(f"Girdi bulunamadı: {girdi_md}")
    pandoc = _pandoc_bul()
    tarayici = _tarayici_bul()
    cikti_pdf.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="tez_pdf_") as td:
        kok = Path(td)
        css_yol = kok / "stil.css"
        html_yol = kok / "rapor.html"
        gecici_pdf = kok / "cikti.pdf"
        css_yol.write_text(CSS, encoding="utf8")
        subprocess.run(
            [str(pandoc), str(girdi_md.resolve()), "-f", "gfm+raw_html", "-t", "html5",
             "--standalone", "--embed-resources", "--css", str(css_yol),
             "--metadata", f"pagetitle={baslik}", "-o", str(html_yol)],
            check=True,
        )
        subprocess.run(
            [str(tarayici), "--headless=new", "--disable-gpu", "--no-sandbox",
             "--no-pdf-header-footer", f"--print-to-pdf={gecici_pdf.resolve()}",
             html_yol.resolve().as_uri()],
            check=True,
        )
        if not gecici_pdf.exists() or gecici_pdf.stat().st_size == 0:
            raise RuntimeError(f"PDF üretilemedi: {cikti_pdf}")
        shutil.copyfile(gecici_pdf, cikti_pdf.with_suffix(".pdf.part"))
        cikti_pdf.with_suffix(".pdf.part").replace(cikti_pdf)
    print(f"PDF hazır: {cikti_pdf} ({cikti_pdf.stat().st_size / 1024:.1f} KB)", flush=True)
    return cikti_pdf


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--girdi", type=Path, required=True)
    p.add_argument("--cikti", type=Path, required=True)
    p.add_argument("--baslik", default="Bitirme Tezi Final Raporu")
    a = p.parse_args()
    uret(a.girdi, a.cikti, baslik=a.baslik)
