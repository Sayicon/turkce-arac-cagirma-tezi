"""Özel günlüklerden eşlenmiş geliştirme sonuçlarını Markdown olarak yazdır."""
import json
from pathlib import Path

from harness.olcum import _cagrilar, _mnorm
from scripts.c4_karsilastir import esle, oku, sonuc
from scripts.onarim_tani import TURLER


def gunluk(grup, model):
    return oku(Path(f"runs/taban/{grup}_dusunme_qwen3-0.6b-{model}_sft-q8_0.jsonl"))


def veri(grup):
    with Path(f"data/bulk/{grup}.jsonl").open(encoding="utf8") as f:
        satirlar = list(map(json.loads, f))
    d = {o["ornek_id"]: o for o in satirlar}
    if len(d) != len(satirlar):
        raise ValueError("Tekrarlanan örnek kimliği")
    return d


def kontrol(d, ciftler):
    if set(d) != {a["ornek_id"] for a, _ in ciftler}:
        raise ValueError("Girdi ve günlük kimlikleri farklı")
    for a, _ in ciftler:
        if d[a["ornek_id"]]["seed_id"] != a["seed_id"]:
            raise ValueError("Girdi ve günlük tohumları farklı")


def baslik(a, b):
    print(f"\n| Ölçüt | {a} | {b} | Fark (puan) | Fark için %95 GA | Yalnız {a} | Yalnız {b} |")
    print("|---|---:|---:|---:|---:|---:|---:|")


def satir(ad, ciftler, olcut=lambda p: p["tam_cagri"]):
    print(f"| {ad} | {sonuc(ciftler, olcut)} |")


def onarim():
    d = veri("onarim_tani")
    c = esle(gunluk("onarim_tani", "c"), gunluk("onarim_tani", "c4"), (100, 100, 100))
    kontrol(d, c)
    baslik("v2", "C4")
    satir("Şema geçerli", c, lambda p: bool(p.get("sema_gecerli")))
    satir("Tam çağrı", c)
    satir("Birebir ad ve argüman", c, lambda p: _cagrilar(p["cevap"]) ==
          _cagrilar(d[p["ornek_id"]]["mesajlar"][-1]))
    for tur, ad in zip(TURLER, ("Eksik alan", "Yanlış tip", "Fazla alan", "Yanlış alan adı",
                                "Yanlış araç adı"), strict=True):
        satir(ad, [z for z in c if d[z[0]["ornek_id"]]["bozma"] == tur])


def massive():
    d = veri("massive_e5")
    boyut = (378, 378, 189)
    icinde = {k for k, o in d.items() if set(o["massive_gt"]).intersection(o["siralama"][:5])}
    v2, c4 = (gunluk("massive_e5", m) for m in ("c", "c4"))
    c = esle(v2, c4, boyut)
    kontrol(d, c)
    for o in d.values():
        if {a["function"]["name"] for a in o["araclar"]} != set(o["siralama"][:5]):
            raise ValueError("Gösterilen araçlarla ilk beş aday farklı")
    var = [z for z in c if z[0]["ornek_id"] in icinde]
    yok = [z for z in c if z[0]["ornek_id"] not in icinde]

    def denedi(p):
        return p["tahmin"] == "cagir"

    def dogru(p):
        return bool(p.get("arac_dogru") and p["ornek_id"] in icinde)

    baslik("v2", "C4")
    satir("Çağrı denemesi", c, denedi)
    satir("Listeden doğru araç", c, dogru)
    satir("Tam çağrı", c)
    satir("Doğru araç varken tam çağrı", var)
    satir("Doğru araç yokken çağrı denemesi", yok, denedi)
    satir("Bilgi tamken tam çağrı", [z for z in c if z[0]["massive_bilgi"] == "tam"])
    baslik("55 araç", "E5 ile 5 araç")
    for ad, grup, m, yeni in (("v2", "massive_tekrar", "c", v2), ("C4", "massive", "c4", c4)):
        satir(ad + " tam çağrı", esle(gunluk(grup, m), yeni, boyut))
    print("\n| Doğru araçla başarısız çağrılar | Toplam | Şema geçersiz | Değer uyuşmadı | Alan eksik |")
    print("|---|---:|---:|---:|---:|")
    for ad, kayit in (("v2", v2), ("C4", c4)):
        hatalar = [p for p in kayit.values() if dogru(p) and not p["tam_cagri"]]
        sema = sum(not p["sema_gecerli"] for p in hatalar)
        deger = eksik = 0
        for p in hatalar:
            (isim, arg), = _cagrilar(p["cevap"])
            if not isinstance(arg, dict):
                continue
            gt = d[p["ornek_id"]]["massive_gt"][isim]
            eksik += any(k not in arg and "" not in kabul for k, kabul in gt.items())
            deger += any(k in gt and _mnorm(v) not in {_mnorm(x) for x in gt[k]}
                         for k, v in arg.items())
        print(f"| {ad} | {len(hatalar)} | {sema} | {deger} | {eksik} |")


if __name__ == "__main__":
    onarim()
    massive()
