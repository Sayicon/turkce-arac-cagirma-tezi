"""Havuz öğelerini DeepSeek'e denetletir; dilbilgisi hatalı, garip ya da konusuna uymayanları atar.

Kullanım: .venv/Scripts/python -u scripts/havuz_suz.py
Öğeler argümanlara (title/text) birebir geçtiği için hatalı Türkçe modele öğretilir ("fotoğrafını çanta koy").
Atılanlar gerekçesiyle harness/havuzlar/_atilanlar.json'a yazılır; işlem tekrar çalıştırılabilir.
"""
import json
from concurrent.futures import ThreadPoolExecutor

from harness import generate
from harness.client import ROOT, chat, get_key

DIZIN = ROOT / "harness" / "havuzlar"
MODEL = "deepseek-v4.1-flash"
SISTEM = ("Türkçe dil uzmanı bir denetçisin. Sana bir listede numaralı öğeler verilecek. Dilbilgisi ya da yazım hatası "
          "olan (ör. eksik ek: 'çanta koy' → 'çantaya koy'), anlamsız, garip, doğal Türkçede kullanılmayan ya da "
          "açıklanan amaca uymayan öğeleri bul. Kusursuz olanlara dokunma. Yalnız ham JSON döndür.")
AMAC = {"etkinlik": "takvime eklenecek etkinlik adı", "yapilacak": "yapılacaklar listesine eklenecek iş (emir kipi)",
        "hatirlatici": "hatırlatıcı metni (emir kipi)", "yerler": "etkinliğin yapılacağı yer",
        "adlar": "Türkçe kişi adı", "istekler": "kişisel asistana yöneltilen istek/aranan bilgi",
        "turler": "asistana araç gerektirmeden yazılan sohbet mesajı türü"}


def _metin(oge):
    if isinstance(oge, str):
        return oge
    if "maddeler" in oge:
        return f"sorgu '{oge['sorgu']}': " + " | ".join(oge["maddeler"])
    return f"{oge['istek']} — kayıt: {oge['snippet']}"


def denetle(ad, alan, ogeler, key):
    amac = AMAC.get(alan, "referans grubu: aynı sorgu sözcüğünü içeren benzer maddeler" if alan == "gruplar"
                    else "kişisel kayıt (istek + kayıttan parça); istek ile parça tutarlı olmalı")
    liste = "\n".join(f"{i}. {_metin(o)}" for i, o in enumerate(ogeler))
    icerik = (f"Liste: {ad} / {alan}. Amaç: {amac}.\n\n{liste}\n\n"
              'Çıktı: {"atilacak": [{"no": 3, "neden": "kısa gerekçe"}]} (sorun yoksa boş liste)')
    r = chat({"model": MODEL, "temperature": 0, "max_tokens": 2000, "thinking": False,
              "response_format": {"type": "json_object"},
              "messages": [{"role": "system", "content": SISTEM}, {"role": "user", "content": icerik}]}, key)
    return {int(x["no"]): x.get("neden", "") for x in generate.ayristir(r["content"])["atilacak"]
            if 0 <= int(x["no"]) < len(ogeler)}


def main():
    key = get_key()
    isler = []
    for yol in sorted(DIZIN.glob("*.json")):
        if yol.name.startswith("_"):
            continue
        veri = json.loads(yol.read_text(encoding="utf-8"))
        for alan, ogeler in veri.items():
            if isinstance(ogeler, list) and ogeler and alan != "saat_araligi":
                isler.append((yol, alan))

    def tek(is_):
        yol, alan = is_
        ogeler = json.loads(yol.read_text(encoding="utf-8"))[alan]
        try:
            return yol, alan, denetle(yol.stem, alan, ogeler, key)
        except Exception as e:  # noqa: BLE001 — denetlenemeyen liste olduğu gibi kalır, raporlanır
            return yol, alan, repr(e)

    yol_log = DIZIN / "_atilanlar.json"
    log = json.loads(yol_log.read_text(encoding="utf-8")) if yol_log.exists() else []
    with ThreadPoolExecutor(4) as ex:
        sonuclar = list(ex.map(tek, isler))
    for yol, alan, atilacak in sonuclar:
        if isinstance(atilacak, str):
            print(f"✗ {yol.stem}/{alan}: {atilacak[:120]}")
            continue
        veri = json.loads(yol.read_text(encoding="utf-8"))
        ogeler = veri[alan]
        for i, neden in sorted(atilacak.items()):
            log.append({"havuz": yol.stem, "alan": alan, "oge": ogeler[i], "neden": neden})
        veri[alan] = [o for i, o in enumerate(ogeler) if i not in atilacak]
        yol.write_text(json.dumps(veri, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"✓ {yol.stem}/{alan}: {len(ogeler)} → {len(veri[alan])}")
    yol_log.write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
