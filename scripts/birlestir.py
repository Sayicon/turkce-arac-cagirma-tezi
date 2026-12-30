"""Toplu üretim parçalarını birleştirir: parçalar arası tekrar eleme, değerlendirme sızıntısı, dağılım raporu.

Kullanım: .venv/Scripts/python scripts/birlestir.py [--egitim "egitim_*"] [--degerlendirme "degerlendirme*"] [--surum v1]
Çıktı: data/bulk/egitim_<surum>.jsonl, data/bulk/degerlendirme_<surum>.jsonl (git dışı, büyük)
       data/rapor_<surum>.md (git'e girer)
"""
import argparse
import collections
import json
import re

from rapidfuzz import fuzz

from harness.client import ROOT
from harness.validate import katla

ESIK = 93  # cli._yaz'daki tekrar eşiğiyle aynı


def _oku(desen):
    ornekler, parcalar = [], []
    for d in sorted((ROOT / "runs").glob(desen)):
        yol = d / "final.jsonl"
        rapor = d / "judge_report.md"
        if rapor.is_file() and not yol.is_file():
            if rapor.read_text(encoding="utf-8").startswith("ATLANDI"):
                continue
            raise FileNotFoundError(f"{yol} eksik. Önce runs arşivini geri yükle (docs/colab.md).")
        if d.is_dir() and yol.exists():
            parcalar.append(d.name)
            ornekler += [json.loads(x) for x in yol.read_text(encoding="utf-8").splitlines()]
    return ornekler, parcalar


def _anahtar(o):
    """Tekrar karşılaştırması için ilk kullanıcı mesajı: katlanmış, noktalamasız."""
    return re.sub(r"[^\w ]", "", katla(o["mesajlar"][0]["content"])).strip()


def tekrar_ele(ornekler, referans=()):
    """Aynı karar bloğu içinde (karşılaştırma sayısını sınırlamak için) yakın tekrarları atar.
    referans: bu metinlere benzeyenler de atılır (değerlendirme sızıntısı)."""
    ref = collections.defaultdict(list)
    for o in referans:
        ref[o["hucre"]["karar"]].append(_anahtar(o))
    tutulan, atilan_tekrar, atilan_sizinti = [], 0, 0
    blok = collections.defaultdict(list)
    for o in ornekler:
        a, karar = _anahtar(o), o["hucre"]["karar"]
        if any(fuzz.ratio(a, r) >= ESIK for r in ref[karar]):
            atilan_sizinti += 1
            continue
        if any(s != o["seed_id"] and fuzz.ratio(a, b) >= ESIK for s, b in blok[karar]):
            atilan_tekrar += 1
            continue
        blok[karar].append((o["seed_id"], a))
        tutulan.append(o)
    return tutulan, atilan_tekrar, atilan_sizinti


def dagilim(ornekler, alan):
    c = collections.Counter(str(o["hucre"].get(alan, "-")) for o in ornekler)
    n = max(1, len(ornekler))
    return " · ".join(f"{k} {v} (%{100 * v / n:.0f})" for k, v in c.most_common())


def parca_tablosu(parcalar):
    """Parça başına öğretmen ve hat kabul oranları (üretilen → kod kuralı → yargıç sonrası son veri)."""
    sat = ["| Parça | Öğretmen | Üretilen | Kod kabulü | Son veri |", "|---|---|---|---|---|"]
    top = collections.defaultdict(lambda: [0, 0, 0])
    for ad in parcalar:
        d = ROOT / "runs" / ad
        rapor = (d / "report.md").read_text(encoding="utf-8")
        m = re.search(r"örnek \(3 varyant/tohum\): (\d+) · kabul: (\d+)", rapor)
        uretilen, kabul = (int(m[1]), int(m[2])) if m else (0, 0)
        satirlar = (d / "final.jsonl").read_text(encoding="utf-8").splitlines()
        son = len(satirlar)
        ogretmen = json.loads(satirlar[0]).get("uretim", {}).get("ogretmen", "-") if satirlar else "-"
        for i, v in enumerate((uretilen, kabul, son)):
            top[ogretmen][i] += v
        sat.append(f"| {ad} | {ogretmen} | {uretilen} | {kabul} | {son} |")
    sat += ["", "| Öğretmen | Üretilen | Kod kabulü | Son veri (üretilene oran) |", "|---|---|---|---|"]
    for og, (u, k, s) in top.items():
        sat.append(f"| {og} | {u} | {k} (%{100 * k / max(1, u):.0f}) | {s} (%{100 * s / max(1, u):.0f}) |")
    return sat + [""]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--egitim", default="egitim_*")
    p.add_argument("--degerlendirme", default="degerlendirme*")
    p.add_argument("--surum", default="v1")
    a = p.parse_args()

    deg, deg_parca = _oku(a.degerlendirme)
    egt, egt_parca = _oku(a.egitim)
    if not deg or not egt:
        p.error("Eğitim veya değerlendirme boş. Arşivi ve dosya desenlerini denetle.")
    deg, deg_tekrar, _ = tekrar_ele(deg)
    egt, egt_tekrar, sizinti = tekrar_ele(egt, referans=deg)

    cikti = ROOT / "data" / "bulk"
    cikti.mkdir(parents=True, exist_ok=True)
    for ad, veri in (("egitim", egt), ("degerlendirme", deg)):
        with open(cikti / f"{ad}_{a.surum}.jsonl", "w", encoding="utf-8") as f:
            for o in veri:
                f.write(json.dumps(o, ensure_ascii=False) + "\n")

    sat = [f"# Veri seti {a.surum}", "",
           f"Eğitim parçaları: {', '.join(egt_parca) or '-'}",
           f"Değerlendirme parçaları: {', '.join(deg_parca) or '-'}", "",
           "| | Eğitim | Değerlendirme |", "|---|---|---|",
           f"| Örnek | **{len(egt)}** | **{len(deg)}** |",
           f"| Tohum | {len({o['seed_id'] for o in egt})} | {len({o['seed_id'] for o in deg})} |",
           f"| Atılan tekrar (parçalar arası) | {egt_tekrar} | {deg_tekrar} |",
           f"| Değerlendirmeyle örtüştüğü için atılan (sızıntı) | {sizinti} | — |", "",
           "## Parçalar ve öğretmenler (tekrar elemeden önce)", ""] + parca_tablosu(deg_parca + egt_parca)
    for baslik, veri in (("Eğitim", egt), ("Değerlendirme", deg)):
        sat += [f"## {baslik} dağılımı", ""]
        og = collections.Counter(o.get("uretim", {}).get("ogretmen", "-") for o in veri)
        sat.append("- **öğretmen:** " + " · ".join(f"{k} {v}" for k, v in og.most_common()))
        for alan in ("karar", "alan", "belirsizlik", "tarih_ifadesi", "saat_ifadesi", "ask_when_unsure",
                     "required_varyasyonu", "cihaz", "heldout"):
            sat.append(f"- **{alan}:** {dagilim(veri, alan)}")
        adim = collections.Counter(sum(1 for m in o["mesajlar"] if m.get("tool_calls")) for o in veri)
        sat += ["- **araç çağrısı adımı:** " + " · ".join(f"{k}: {v}" for k, v in sorted(adim.items())), ""]
    (ROOT / "data" / f"rapor_{a.surum}.md").write_text("\n".join(sat) + "\n", encoding="utf-8")
    print("\n".join(sat))


if __name__ == "__main__":
    main()
