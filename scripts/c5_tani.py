"""C5 öncesi tanı. Kimliklere elle atanan etiketleri özel C4 günlükleriyle doğrula."""
from collections import Counter
import json
from pathlib import Path
import re

from harness.olcum import RET, _cagrilar, katla
from scripts.c4_ek_deneyler import gunluk, veri
from scripts.c4_karsilastir import esle, oku

W2C_RET = re.compile(r"üzgünüm|özür dilerim|yapamıyorum|yapamam|sağlayamıyorum|desteklemediğim|yeteneğim yok|erişimim yok|aracım yok", re.I)
W2C_MANTIK = re.compile(r"hesapla|programlama|veri işleme|matematik|algoritma|kod çalıştır|liste|dizi", re.I)


def egitim(yol):
    say = Counter()
    with yol.open(encoding="utf8") as f:
        for o in map(json.loads, f):
            say["aday"] += 1
            kaynak = o.get("kaynak") or ""
            oid = str(o.get("id") or "")
            araclar = o.get("tools") or []
            if len(araclar) == 0:
                say["aracsiz"] += 1
            if kaynak == "bilalabic/when2call":
                say["w2c"] += 1
                a0 = next((m.get("content") or "" for m in o["messages"] if m["role"] == "assistant"), "")
                if len(araclar) == 0:
                    say["w2c_aracsiz"] += 1
                    if W2C_RET.search(a0):
                        say["w2c_aracsiz_ret"] += 1
                if W2C_RET.search(a0) and W2C_MANTIK.search(a0):
                    say["w2c_mantik_ret"] += 1
            kullanici = ""
            ilk_asistan = True
            for m in o["messages"]:
                if m["role"] == "user":
                    kullanici = m.get("content") or ""
                if m["role"] != "assistant" or m.get("egitim_disi"):
                    continue
                cagrilar = _cagrilar(m)
                adlar = [a for a, _ in cagrilar]
                say["hedef"] += len(adlar)
                say["coklu"] += len(adlar) > 1
                if kaynak == "bilalabic/xlam" and len(adlar) > 1:
                    say["xlam_coklu"] += 1
                    if len(adlar) != len(set(adlar)):
                        say["xlam_ayni_arac_coklu"] += 1
                    if any(x in cagrilar[:j] for j, x in enumerate(cagrilar)):
                        say["xlam_tekrar"] += 1
                if kaynak == "cekirdek" and "cesit" in oid and ilk_asistan and len(araclar) >= 15:
                    say["cesit_uzun"] += 1
                    say["cesit_uzun_cagir" if adlar else "cesit_uzun_metin"] += 1
                say["iptal_ad"] += sum(bool(re.search("cancel|freeze|iptal|dondur", a, re.I)) for a in adlar)
                if re.search(r"\b(iptal|dondur)", kullanici, re.I):
                    say["iptal_istek" if adlar else "iptal_metin"] += 1
                    say["takvim_liste"] += "calendar_list_events" in adlar
                    say["silme"] += any(a.endswith("_delete") or a == "calendar_delete_event" for a in adlar)
                if ilk_asistan and re.search(r"\b(iptal|dondur|sil)\b", kullanici, re.I):
                    if adlar and any(a.endswith("_list") or a == "calendar_list_events" for a in adlar):
                        say["ilk_iptal_liste"] += 1
                ilk_asistan = False
    return say

# Her satırdaki kimlikler tek bir birincil gerekçeyle işaretlendi.
YENI = {
    "ret": "1-006 1-011 2-012 2-017 3-022 3-034 4-017",
    "teklif": "4-002 4-014 4-023",
    "soru": "1-018 1-074 2-023 2-024 2-058 2-067 2-074 3-016 3-045 4-005 4-026",
    "ters_islem": "1-002 1-020 3-010 3-067 4-018 4-019 4-025 4-052",
    "yanlis_arac": "1-004 1-017 2-009 2-010 2-059 3-069",
    "alternatif_arac": "2-064",
    "zaman": "1-007 1-014 1-071 2-006 2-055 3-006 4-006 4-024 4-048",
    "konum": "2-011 2-018 2-037 2-040 2-056",
    "icerik": "1-008 1-015 2-028 2-051 2-063 3-020 3-051 3-064 4-021",
    "varsayim": "1-070 1-072 1-075 4-051 4-053",
    "ifade": "2-060 2-072 4-007 4-046 4-050",
}

SOR = {
    "degistiren": "1-031 1-038 1-042 1-043 1-044 3-026 3-035 3-057 3-075 4-035",
    "okuyan": "1-033 2-005 2-030 2-057 2-061 4-034 4-037 4-038 4-039",
}

# Her iki varyant aynı sınıftaysa yalnız tohumun sayısı yazılır.
MASSIVE = {
    "gosterim": "4319 6074 1452 14406",
    "yorum": "13982 10427 13666 6147 1090 4254 13685 12442 10786-hayir",
    "alan": "1750 319 2166 10679 11867 1719 2447 11942 8107 10471 8640",
    "anlam": "13165 15298 12182 7295 1176 11133 13459 8410 4048 9941 5554 4112 3568 1454 7055 17075 10786-evet 14874 2957 884 12256 11306 15333 11634 1941 5584 10940 3091",
    "belirsiz": "411 2496",
}



def etiketle(kayitlar, plan, onek):
    etiket = {}
    for grup, ids in plan.items():
        for kod in ids.split():
            anahtar = onek + kod
            eslesen = [i for i in kayitlar if i == anahtar or i.rsplit("-", 1)[0] == anahtar]
            if not eslesen:
                raise ValueError(f"Karşılıksız etiket {anahtar}")
            for i in eslesen:
                if i in etiket:
                    raise ValueError(f"Çift etiket {i}")
                etiket[i] = grup
    if etiket.keys() != kayitlar.keys():
        raise ValueError(f"Eksik etiket {kayitlar.keys() - etiket.keys()}")
    return Counter(etiket.values())


def incele():
    yeni = gunluk("bagimsiz", "c4")
    m = gunluk("massive_e5", "c4")
    d = veri("massive_e5")
    if len(yeni) != 300 or len(m) != 378:
        raise ValueError("Eksik günlük")
    hatalar = {i: p for (i, _), p in yeni.items() if p["altin"] == "cagir" and not p["tam_cagri"]}
    soru = {i: p for (i, _), p in yeni.items() if p["altin"] == "sor" and p["tahmin"] == "cagir"}
    arg = {i: p for (i, _), p in m.items() if p.get("arac_dogru") and not p["tam_cagri"]}
    print(etiketle(hatalar, YENI, "bagimsiz"))
    print(etiketle(soru, SOR, "bagimsiz"))
    print(etiketle(arg, MASSIVE, "massive-"))
    print(Counter((p["karar"], p["tahmin"]) for p in hatalar.values()))
    print(Counter((p["tahmin"], bool(RET.search(katla(p["cevap"]["content"] or ""))))
                  for (i, _), p in m.items() if p["massive_bilgi"] == "tam"
                  and set(d[i]["siralama"][:5]).intersection(d[i]["massive_gt"])))


def _niyet_say(kayitlar):
    sonuc = {}
    for tur in ("hedef", "eksik", "bildirim", "liste"):
        grup = [p for p in kayitlar if p["ornek_id"].endswith("-" + tur)]
        if len(grup) != 25:
            raise ValueError(tur)
        say = Counter()
        for p in grup:
            c = _cagrilar(p["cevap"])
            say["tam"] += bool(p.get("tam_cagri"))
            say["cagrisiz"] += not c
            say["iptal"] += any(ad.endswith("_cancel") for ad, _ in c)
            say["coklu_iptal"] += sum(ad.endswith("_cancel") for ad, _ in c) > 1
            say["liste_ekli"] += any(ad.endswith("_list") for ad, _ in c)
            say["tekrar"] += len(c) > 1 and any(x in c[:j] for j, x in enumerate(c))
            say["soru"] += p["tahmin"] == "sor"
        sonuc[tur] = say
    return sonuc


def niyet():
    modeller = [("v2", gunluk("niyet_tani", "c")), ("C4", gunluk("niyet_tani", "c4"))]
    taban_yol = Path("runs/taban/niyet_tani_dusunme_qwen3-0.6b-q8_0.jsonl")
    if taban_yol.exists():
        modeller.insert(0, ("taban", oku(taban_yol)))
    ciftler = esle(modeller[-2][1], modeller[-1][1], (100, 100, 25))
    if len(modeller) == 3:
        esle(modeller[0][1], modeller[-1][1], (100, 100, 25))
    for ad, veri_map in modeller:
        ozet = _niyet_say(list(veri_map.values()))
        for tur, say in ozet.items():
            print(ad, tur, say)


if __name__ == "__main__":
    incele()
    niyet()
    print(egitim(Path("data/bulk/c4_aday/aday.jsonl")))
