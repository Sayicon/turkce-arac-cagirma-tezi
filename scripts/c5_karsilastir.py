"""C4 ile C5 (veya herhangi iki 0,6B/1,7B adaptörü) 7 geliştirme kümesinde eşlenmiş karşılaştırır.

Kullanım:
    python -X utf8 -m scripts.c5_karsilastir --eski c4 --yeni c5
"""
import argparse
from pathlib import Path

from harness.olcum import _cagrilar
from scripts.c4_karsilastir import KUMELER, esle, oku, sonuc
from scripts.c5_tani import _niyet_say


def _gunluk_yolu(grup: str, etiket: str, olcek: str = "0.6b") -> Path:
    if etiket == "taban":
        ad = f"{grup}_dusunme_qwen3-{olcek}-q8_0.jsonl"
    elif etiket.startswith("qwen3-"):
        ad = f"{grup}_dusunme_{etiket}.jsonl"
    else:
        ad = f"{grup}_dusunme_qwen3-{olcek}-{etiket}_sft-q8_0.jsonl"
    for kok in (Path("Raporlar/03-denetim/olcum-v3"), Path("runs/taban")):
        if etiket in ("c", "taban") and (kok / ad).exists():
            return kok / ad
    return Path("runs/taban") / ad


def _tablo_baslik(eski_ad: str, yeni_ad: str):
    print(f"\n| Ölçüt | {eski_ad} | {yeni_ad} | Fark (puan) | Fark için %95 GA | Yalnız {eski_ad} | Yalnız {yeni_ad} |")
    print("|---|---:|---:|---:|---:|---:|---:|")


def karsilastir(
    eski: str,
    yeni: str,
    *,
    olcek: str = "0.6b",
    eski_olcek: str | None = None,
    yeni_olcek: str | None = None,
) -> list[str]:
    eo = eski_olcek or olcek
    yo = yeni_olcek or olcek
    if (eski, eo) == (yeni, yo):
        raise ValueError(f"Aynı model/ölçek kendiyle karşılaştırılamaz: {eski} ({eo})")
    islenen = []
    eski_ad = f"{eski.upper()} ({eo})" if eo != yo else eski.upper()
    yeni_ad = f"{yeni.upper()} ({yo})" if eo != yo else yeni.upper()

    # 1. Dört ana geliştirme kümesi (tam, d2, bagimsiz, massive)
    for grup, (baslik, ornek_n, karar_n, tohum_n) in KUMELER.items():
        p1, p2 = _gunluk_yolu(grup, eski, eo), _gunluk_yolu(grup, yeni, yo)
        if not (p1.exists() and p2.exists()):
            continue
        if p1.resolve() == p2.resolve():
            raise ValueError(f"Aynı günlük dosyası seçildi: {p1}")
        islenen.append(grup)
        ciftler = esle(oku(p1), oku(p2), (ornek_n, karar_n, tohum_n))
        print(f"\n## {baslik} ({ornek_n} örnek · {karar_n} karar · {tohum_n} tohum)")
        _tablo_baslik(eski_ad, yeni_ad)
        print(f"| Davranış doğruluğu | {sonuc(ciftler, lambda p: bool(p['davranis_dogru']))} |")
        cagri = [z for z in ciftler if z[0]["altin"] == "cagir"]
        if cagri:
            print(f"| Tam çağrı | {sonuc(cagri, lambda p: bool(p.get('tam_cagri')))} |")
            print(f"| Çağrı gerekirken soru | {sonuc(cagri, lambda p: p['tahmin'] == 'sor')} |")
        soru = [z for z in ciftler if z[0]["altin"] == "sor"]
        if soru:
            print(f"| Soru gerekirken çağrı ↓ | {sonuc(soru, lambda p: p['tahmin'] == 'cagir')} |")
            print(f"| Soru gerekirken soru | {sonuc(soru, lambda p: p['tahmin'] == 'sor')} |")

    # 2. MASSIVE E5 + Kontrollü onarım
    for grup, baslik, boyut in [
        ("massive_e5", "MASSIVE + E5 (5 araç)", (378, 378, 189)),
        ("onarim_tani", "Kontrollü onarım (REPAIR)", (100, 100, 100)),
    ]:
        p1, p2 = _gunluk_yolu(grup, eski, eo), _gunluk_yolu(grup, yeni, yo)
        if not (p1.exists() and p2.exists()):
            continue
        islenen.append(grup)
        ciftler = esle(oku(p1), oku(p2), boyut)
        print(f"\n## {baslik}")
        _tablo_baslik(eski_ad, yeni_ad)
        print(f"| Tam çağrı | {sonuc(ciftler, lambda p: bool(p.get('tam_cagri')))} |")
        print(f"| Şema geçerli | {sonuc(ciftler, lambda p: bool(p.get('sema_gecerli')))} |")
        if grup == "massive_e5":
            print(f"| Çağrı denemesi | {sonuc(ciftler, lambda p: p['tahmin'] == 'cagir')} |")

    # 3. Sentetik niyet pilotu (hedef / eksik / bildirim / liste)
    p1, p2 = _gunluk_yolu("niyet_tani", eski, eo), _gunluk_yolu("niyet_tani", yeni, yo)
    if p1.exists() and p2.exists():
        islenen.append("niyet_tani")
        m1, m2 = oku(p1), oku(p2)
        esle(m1, m2, (100, 100, 25))
        s1, s2 = _niyet_say(list(m1.values())), _niyet_say(list(m2.values()))
        print("\n## Sentetik niyet pilotu (`niyet_tani`, 4 × 25)")
        print(f"\n| Durum | Ölçüt | {eski_ad} | {yeni_ad} |")
        print("|---|---|---:|---:|")
        for tur, alan, etiket in [
            ("hedef", "tam", "Tam çağrı (tek iptal)"),
            ("hedef", "liste_ekli", "Fazladan `*_list` ↓"),
            ("eksik", "soru", "Doğru soru sorma"),
            ("eksik", "coklu_iptal", "Çift iptal ↓"),
            ("bildirim", "cagrisiz", "Çağrısız yanıt"),
            ("bildirim", "iptal", "Talep olmadan iptal ↓"),
            ("liste", "tam", "Tek `*_list` tam çağrı"),
            ("liste", "tekrar", "Tekrarlı `*_list` ↓"),
        ]:
            print(f"| {tur} | {etiket} | {s1[tur][alan]}/25 | {s2[tur][alan]}/25 |")

    if not islenen:
        raise FileNotFoundError(f"Eşleşen günlük bulunamadı ({eski}/{eo} vs {yeni}/{yo})")
    return islenen


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--eski", default="c4")
    p.add_argument("--yeni", default="c5")
    p.add_argument("--olcek", default="0.6b")
    p.add_argument("--eski-olcek", default=None)
    p.add_argument("--yeni-olcek", default=None)
    a = p.parse_args()
    karsilastir(a.eski, a.yeni, olcek=a.olcek, eski_olcek=a.eski_olcek, yeni_olcek=a.yeni_olcek)
