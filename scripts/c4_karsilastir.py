"""Aynı kararları tohum düzeyinde eşleyerek v2 karışımı ile C4'ü karşılaştır."""
import argparse
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

from harness.olcum import _cagrilar, _guven, arguman_karsilastir


# Örnek, karar noktası, tohum sayıları. Aynı tohumdaki varyantlar bağımsız değildir.
KUMELER = {
    "tam": ("Tanıdık araçlar", 919, 1639, 349),
    "d2": ("İkinci geliştirme", 873, 1478, 330),
    "bagimsiz": ("Yeni araçlar", 300, 300, 300),
    "massive": ("MASSIVE Türkçe", 378, 378, 189),
}


def oku(yol):
    kayitlar = {}
    with yol.open(encoding="utf8") as f:
        for p in map(json.loads, f):
            key = (p["ornek_id"], p["j"])
            if key in kayitlar or p.get("olcum_surumu") != 3 or not p.get("seed_id"):
                raise ValueError(f"Çift karar, eksik tohum veya sürüm farkı {yol} {key}")
            if p.get("hata") or p["tahmin"] == "hata":
                raise ValueError(f"İstek hatası {yol} {key}")
            kayitlar[key] = p
    return kayitlar


def esle(eski, yeni, boyut):
    if eski.keys() != yeni.keys():
        raise ValueError("Karar anahtarları farklı")
    n = (len({k[0] for k in eski}), len(eski), len({p["seed_id"] for p in eski.values()}))
    if n != boyut:
        raise ValueError(f"Beklenen {boyut}, eldeki {n}")
    ciftler = []
    for k in sorted(eski):
        a, b = eski[k], yeni[k]
        if any(a.get(f) != b.get(f) for f in ("seed_id", "altin", "nokta", "karar", "ask", "massive_bilgi")):
            raise ValueError(f"Karar etiketi uyuşmuyor {k}")
        ciftler.append((a, b))
    return ciftler


def sonuc(ciftler, olcut):
    farklar = [(a, int(olcut(b)) - int(olcut(a))) for a, b in ciftler]
    n = len(ciftler)
    if not n:
        return "— | — | — | — | — | —"
    x, y = (sum(olcut(c[i]) for c in ciftler) for i in (0, 1))
    say = Counter(f for _, f in farklar)
    ga = _guven(farklar, tekrar=2000).replace("–", " ile ")
    return (f"{x}/{n} (%{100*x/n:.1f}) | {y}/{n} (%{100*y/n:.1f}) | "
            f"{100*(y-x)/n:+.1f} | {ga} | {say[-1]} | {say[1]}").replace(".", ",")


def cagri_sonucu(p):
    if p["tahmin"] != "cagir":
        return "Soru" if p["tahmin"] == "sor" else "Diğer yanıt veya boş"
    if not p.get("arac_dogru"):
        return "Araç seçimi veya çağrı sayısı yanlış"
    return "Tam doğru" if p["tam_cagri"] else "Araç doğru, argüman veya şema yanlış"


def gun_farki(a, b):
    """Gün farklı, saat, dakika ve UTC farkı aynı. Tarihsiz saatler hariç."""
    try:
        x, y = datetime.fromisoformat(a), datetime.fromisoformat(b)
    except (TypeError, ValueError):
        return False
    return (len(a) >= 16 and len(b) >= 16 and x.date() != y.date()
            and (x.hour, x.minute, x.utcoffset()) == (y.hour, y.minute, y.utcoffset()))


def alan_hatalari(p, altin):
    if not p.get("arac_dogru") or p["tam_cagri"]:
        return set()
    hatalar = set()
    for (_, a), (_, b) in zip(sorted(_cagrilar(altin), key=lambda x: x[0]),
                              sorted(_cagrilar(p["cevap"]), key=lambda x: x[0]), strict=True):
        if not isinstance(b, dict):
            continue
        fark = arguman_karsilastir(a, b)
        for alan in fark["yanlis"]:
            if alan in ("start", "time") and gun_farki(a[alan], b[alan]):
                hatalar.add("Gün farklı, saat ve UTC farkı aynı (start veya time)")
            if alan == "query":
                hatalar.add("Arama metni eşleşmedi (query)")
        if "date" in fark["fazla"]:
            hatalar.add("Referansta olmayan tarih eklendi (date)")
    return hatalar


def tani(ciftler, yol):
    with yol.open(encoding="utf8") as f:
        mesajlar = {o["ornek_id"]: o["mesajlar"] for o in map(json.loads, f)}
    say = [Counter(), Counter()]
    for cift in ciftler:
        for i, p in enumerate(cift):
            altin = mesajlar[p["ornek_id"]][p["j"]]
            say[i].update(alan_hatalari(p, altin))
    return ["", "| Seçilmiş uyuşmazlıklar | v2 | C4 |", "|---|---:|---:|"] + [
        f"| {k} | {say[0][k]} | {say[1][k]} |" for k in sorted(say[0].keys() | say[1].keys())]


def tablo(ad, ciftler):
    baslik, ornek, karar, tohum = KUMELER[ad]
    cagir = [(a, b) for a, b in ciftler if a["altin"] == "cagir"]
    sor = [(a, b) for a, b in ciftler if a["altin"] == "sor"]
    metrikler = [
        ("Davranış doğruluğu", ciftler, lambda p: p["davranis_dogru"]),
        ("Tam çağrı", cagir, lambda p: p["tam_cagri"]),
        ("Çağrı gerekirken soru", cagir, lambda p: p["tahmin"] == "sor"),
        ("Soru gerekirken çağrı", sor, lambda p: p["tahmin"] == "cagir"),
        ("Soru gerekirken soru", sor, lambda p: p["tahmin"] == "sor"),
    ]
    if ad == "massive":
        tam = [(a, b) for a, b in ciftler if a["massive_bilgi"] == "tam"]
        metrikler.append(("Bilgi tam etiketli alt kümede tam çağrı", tam, lambda p: p["tam_cagri"]))
    satir = [f"## {baslik}", "", f"{ornek} örnek · {karar} karar · {tohum} tohum", "",
             "| Olay | v2 | C4 | Fark (puan) | Fark için %95 GA | Yalnız v2 | Yalnız C4 |",
             "|---|---:|---:|---:|---:|---:|---:|"]
    for isim, grup, islev in metrikler:
        if grup:
            satir.append(f"| {isim} | {sonuc(grup, islev)} |")
    satir += ["", "| Çağrı gerekenlerde yanıt türü | v2 | C4 |", "|---|---:|---:|"]
    eski, yeni = (Counter(cagri_sonucu(c[i]) for c in cagir) for i in (0, 1))
    for tur in sorted(eski.keys() | yeni.keys()):
        satir.append(f"| {tur} | {eski[tur]} | {yeni[tur]} |")
    return satir


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--eski", type=Path, default=Path("Raporlar/03-denetim/olcum-v3"))
    parser.add_argument("--yeni", type=Path, default=Path("runs/taban"))
    parser.add_argument("--tani", action="store_true", help="MASSIVE tekrarını ve 5 araçlı denemeyi ekle")
    args = parser.parse_args()
    rapor = ["# C4 ve v2 karışımı · eşlenmiş geliştirme ölçümü", "",
             "Qwen3-0.6B, Q8_0, düşünme açık, 2.048 çıktı tokenı ve sıcaklık 0. Her karar noktasında aynı referans geçmişi verildi. "
             "Karar türü doğruluğu ile araç, şema ve argümanların birlikte doğruluğu ayrı ölçüldü. "
             "Soru sınıfı Türkçe kalıplarla belirlenir, sorunun doğru eksik alanı hedeflediğini tek başına göstermez.", "",
             "Fark C4 eksi v2, yüzde puan cinsindendir. Son iki sütun olayın yalnız bir modelde görüldüğü eşlenmiş kararları sayar. "
             "Güven aralıkları tohum düzeyinde eşlenmiş 2.000 bootstrap tekrarıyla hesaplandı. Eğitim tekrarları arasındaki değişkenliği kapsamaz. "
             "Bu sonuçlar geliştirme amaçlıdır, karşılaştırmalara çoklu test düzeltmesi uygulanmadı.", "",
             "MASSIVE'de tüm altın kararlar çağrıdır. Davranış doğruluğu sadece çağrı yapılıp yapılmadığını gösterir. "
             "378 karar 189 isteğin ikişer varyantından gelir. Bu sette soru yerine çağrı oranı tanımlı değildir.", "",
             "Seçilmiş uyuşmazlıklar sonradan incelendi. Doğru araç seçilmişken her karar aynı satırda en fazla bir kez sayılır. "
             "Satırlar birbiriyle örtüşebilir. Arama metninin referanstan farklı olması, aramanın başarısız olduğunu tek başına göstermez."]
    for ad, (_, *boyut) in KUMELER.items():
        eski = oku(args.eski / f"{ad}_dusunme_qwen3-0.6b-c_sft-q8_0.jsonl")
        yeni = oku(args.yeni / f"{ad}_dusunme_qwen3-0.6b-c4_sft-q8_0.jsonl")
        ciftler = esle(eski, yeni, tuple(boyut))
        rapor += [""] + tablo(ad, ciftler)
        if ad in ("tam", "d2"):
            veri = "degerlendirme_v1" if ad == "tam" else "degerlendirme2_v2temiz"
            rapor += tani(ciftler, Path("data/bulk") / f"{veri}.jsonl")
        if ad == "massive" and args.tani:
            tekrar = oku(args.yeni / "massive_tekrar_dusunme_qwen3-0.6b-c_sft-q8_0.jsonl")
            kisa = oku(args.yeni / "massive_tani5_dusunme_qwen3-0.6b-c4_sft-q8_0.jsonl")

            def yanit(p):
                c = p["cevap"]
                return c["content"], [t["function"] for t in c["tool_calls"] or []]

            ayni = sum(yanit(a) == yanit(b) for a, b in esle(eski, tekrar, tuple(boyut)))
            karsilastirma = esle(yeni, kisa, tuple(boyut))
            rapor += ["", "## MASSIVE için ek kontroller", "",
                      f"v2, C4 ile aynı ortamda yeniden çalıştırıldı. {ayni}/{len(tekrar)} kararda metin ve araç çağrılarının içeriği eski günlükle aynı. Rastgele çağrı kimlikleri dikkate alınmadı.", "",
                      "C4'e aynı girdiler bu kez doğru araç ve dört çeldiriciyle verildi. Aynı tohumun iki varyantına aynı araçlar sunuldu. "
                      "Beklenen aracı seçmek için referans etiketi kullanıldı. Bu, gerçek bir araç seçicinin performansı veya ana testin yerine geçecek bir sonuç değildir.", "",
                      "| Olay | 55 araç | 5 araç | Fark (puan) | Fark için %95 GA | Yalnız 55 | Yalnız 5 |",
                      "|---|---:|---:|---:|---:|---:|---:|"]
            for isim, fn in (("Çağrı denemesi", lambda p: p["tahmin"] == "cagir"),
                             ("Doğru araç", lambda p: p.get("arac_dogru", False)),
                             ("Tam çağrı", lambda p: p["tam_cagri"])):
                rapor.append(f"| {isim} | {sonuc(karsilastirma, fn)} |")
    print("\n".join(rapor))


if __name__ == "__main__":
    main()
