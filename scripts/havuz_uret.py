"""Tohum havuzlarını öğretmene ürettirir, kodla süzer: harness/havuzlar/<ad>.json.

Kullanım: .venv/Scripts/python scripts/havuz_uret.py [--sadece kavram_saglik,adlar]
Elle yazılmış havuzlar (seeds.py) 6.000 tohumda yüzlerce kez tekrar ederdi; bu havuzlar onları genişletir.
Held-out değerlendirme alanları (specs/02 §7) kapsam dışı havuzuna giremez.
"""
import argparse
import json
import re
from concurrent.futures import ThreadPoolExecutor

from harness import generate
from harness.client import ROOT, chat, get_key
from harness.validate import katla

DIZIN = ROOT / "harness" / "havuzlar"
MODEL = "mimo-v2.6-pro"
YENI_KONULAR = {"seyahat": "seyahat, tatil, ulaşım", "alisveris": "alışveriş, sipariş, iade",
                "evcil_hayvan": "evcil hayvan bakımı", "finans": "bütçe, banka, ödeme, birikim",
                "hobi": "hobiler, kurslar, kişisel gelişim", "arac": "araba, servis, sigorta, muayene",
                "cocuk": "çocuk, okul veli işleri, kreş", "topluluk": "gönüllülük, dernek, mahalle, kulüp"}
ESKI_KONULAR = {"saglik": "sağlık", "is": "iş hayatı", "okul": "üniversite/okul", "aile": "aile",
                "ev": "ev işleri ve kira", "spor": "spor", "resmi": "resmî işler", "sosyal": "sosyal hayat"}
# Held-out araç alanları: eğitimde "kapsam dışı" diye öğretilmemeli
HELDOUT_YASAK = re.compile(r"\bnot (al|tut|defter)|\bnotlar|zamanlay|sayac|kronometre|harcama|masraf|gider|"
                           r"alisveris listesi|market listesi|aliskanlik|rutin takib")

SISTEM = ("Sen veri havuzu hazırlayan titiz bir Türkçe veri yazarısın. Yalnız ham, geçerli JSON döndür. "
          "Çeşitlilik çok önemli: birbirine benzeyen, aynı kalıptan çıkan öğeler yazma. Gerçekçi, Türkiye'de "
          "yaşayan sıradan insanların hayatından örnekler ver. Kişisel veri (gerçek telefon, TC, adres) yazma.")


def istemler() -> dict[str, str]:
    i = {}
    for k, ad in {**ESKI_KONULAR, **YENI_KONULAR}.items():
        i[f"kavram_{k}"] = (
            f"Konu: {ad}. Kişisel asistan verisi için şu listeleri üret:\n"
            '- "etkinlik": takvime eklenecek 25 farklı etkinlik adı (küçük harfle başlayan ad öbeği, 2-5 sözcük; ör. "diş hekimi randevusu")\n'
            '- "yapilacak": 25 farklı yapılacak iş (emir kipi, 2-6 sözcük; ör. "kira sözleşmesini yenile")\n'
            '- "hatirlatici": 25 farklı hatırlatıcı metni (emir kipi, 2-6 sözcük; ör. "ilacını iç")\n'
            '- "yerler": bu etkinliklerin olabileceği 10 farklı yer (ör. "Kadıköy noterliği", "spor salonu")\n'
            '- "saat_araligi": bu konudaki etkinliklerin makul başlangıç saat aralığı, [en erken, en geç] tam saat (7-23)\n'
            'Çıktı: {"etkinlik": [...], "yapilacak": [...], "hatirlatici": [...], "yerler": [...], "saat_araligi": [a, b]}')
    i["adlar"] = ('Türkiye\'de yaygın ve az yaygın 160 farklı kişi adı (yalnız ad, soyad yok; kadın ve erkek karışık; '
                  'yaş kuşaklarına yayılmış). Çıktı: {"adlar": [...]}')
    i["referans_yapilacak"] = (
        'Yapılacaklar listesinde aynı anahtar sözcüğü paylaşan madde grupları üret (kullanıcı "fatura ile ilgili maddeyi '
        'işaretle" dediğinde hangisi olduğu belirsiz kalsın diye). 40 grup; her grupta bir "sorgu" (tek sözcük, '
        'ör. "fatura") ve bu sözcüğü AYNEN içeren 2-3 farklı madde (emir kipi). '
        'Çıktı: {"gruplar": [{"sorgu": "fatura", "maddeler": ["Elektrik faturasını öde", "Su faturasını öde"]}]}')
    i["referans_hatirlatici"] = i["referans_yapilacak"].replace("Yapılacaklar listesinde", "Hatırlatıcılarda").replace(
        "maddeyi işaretle", "hatırlatıcıyı sil").replace('"fatura"', '"anne"').replace(
        '["Elektrik faturasını öde", "Su faturasını öde"]', '["Annemi ara", "Annemin ilaçlarını al"]').replace(
        '"sorgu": "fatura"', '"sorgu": "anne"')
    for parca in (1, 2):
        i[f"hafiza_{parca}"] = (
            'Kullanıcının geçmiş konuşmalarında, notlarında ve fotoğraflarında aranabilecek 40 farklı bilgi kaydı üret. '
            'Her kayıt: "istek" (kullanıcının hatırlamak istediği şey, ör. "Ali\'nin önerdiği kitabın adı"), "query" '
            '(kısa arama sorgusu), "type" (conversation | note | image), "snippet" (kayıttan 1-2 cümlelik parça; '
            'conversation ise "Ad: söz" biçiminde; image ise fotoğrafın kısa betimi), "gun_once" (kaç gün önce, 1-400). '
            + ("Konular: iş, okul, aile, arkadaşlar, alışveriş." if parca == 1 else "Konular: sağlık, seyahat, ev, hobiler, finans.")
            + ' Çıktı: {"kayitlar": [...]}')
    i["hafiza_bos"] = ('Kullanıcının geçmiş kayıtlarında arayıp BULUNAMAYACAK 50 farklı bilgi isteği (ör. "geçen sene '
                       'gittiğimiz konserin bilet bilgisi"). Çıktı: {"istekler": [...]}')
    i["kapsam_disi"] = (
        'Takvim, yapılacaklar, hatırlatıcı, alarm, kişi arama ve kişisel kayıt araması yapabilen bir telefon asistanının '
        'YAPAMAYACAĞI 60 farklı istek türü (ör. "birine WhatsApp mesajı göndermek", "taksi çağırmak", "hava durumunu '
        'öğrenmek", "döviz kurunu sormak", "müzik açmak", "internette arama yapmak", "ödeme/para transferi yapmak", '
        '"akıllı ev cihazı kontrol etmek"). Not alma, zamanlayıcı, harcama kaydı, alışveriş listesi ve alışkanlık takibi '
        'YAZMA. Her öğe kısa bir eylem tanımı. Çıktı: {"istekler": [...]}')
    i["sohbet"] = ('Kişisel asistana araç gerektirmeyen 50 farklı sohbet mesajı türü (ör. "selamlaşma", "teşekkür", '
                   '"kısa bir zaman yönetimi tavsiyesi isteme", "basit bir genel kültür sorusu"). Güncel bilgi '
                   'gerektiren (haber, kur, hava) türler YAZMA. Çıktı: {"turler": [...]}')
    return i


def _liste(x, en_az=1, en_cok=120):
    return isinstance(x, list) and en_az <= len(x) <= en_cok and all(isinstance(s, str) and s.strip() for s in x)


def suz(ad: str, d: dict) -> dict:
    """Biçim ve tutarlılık süzgeci; tekrarları atar. Geçersiz öğe sessizce düşer, sayı raporlanır."""
    tekil = lambda xs: list(dict.fromkeys(s.strip() for s in xs if 2 <= len(s.strip()) <= 80))
    if ad.startswith("kavram_"):
        a, b = d["saat_araligi"]
        assert 7 <= int(a) < int(b) <= 23
        return {k: tekil(d[k]) for k in ("etkinlik", "yapilacak", "hatirlatici", "yerler")} | {"saat_araligi": [int(a), int(b)]}
    if ad == "adlar":
        return {"adlar": [s for s in tekil(d["adlar"]) if re.fullmatch(r"[A-ZÇĞİÖŞÜ][a-zçğıöşüâî]+", s)]}
    if ad.startswith("referans_"):
        out = []
        for g in d["gruplar"]:
            sorgu, mad = g["sorgu"].strip().lower(), tekil(g["maddeler"])
            mad = [m for m in mad if katla(sorgu) in katla(m)]
            if len(mad) >= 2 and " " not in sorgu:
                out.append({"sorgu": sorgu, "maddeler": mad[:3]})
        return {"gruplar": out}
    if ad.startswith("hafiza_") and ad != "hafiza_bos":
        out = [k for k in d["kayitlar"] if k.get("type") in ("conversation", "note", "image")
               and all(isinstance(k.get(f), str) and k[f].strip() for f in ("istek", "query", "snippet"))
               and isinstance(k.get("gun_once"), int) and 1 <= k["gun_once"] <= 400]
        return {"kayitlar": out}
    if ad == "kapsam_disi":
        return {"istekler": [s for s in tekil(d["istekler"]) if not HELDOUT_YASAK.search(katla(s))]}
    if ad == "hafiza_bos":
        return {"istekler": tekil(d["istekler"])}
    if ad == "sohbet":
        return {"turler": tekil(d["turler"])}
    raise KeyError(ad)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--sadece", default="")
    a = p.parse_args()
    DIZIN.mkdir(exist_ok=True)
    hepsi = istemler()
    secim = {k: v for k, v in hepsi.items() if not a.sadece or k in a.sadece.split(",")}
    key = get_key()

    def tek(item):
        ad, icerik = item
        for _ in range(3):
            try:
                r = chat({"model": MODEL, "temperature": 1.0, "max_tokens": 6000, "thinking": False,
                          "response_format": {"type": "json_object"},
                          "messages": [{"role": "system", "content": SISTEM}, {"role": "user", "content": icerik}]}, key)
                ham = generate.ayristir(r["content"])
                return ad, suz(ad, ham), r["usage"]
            except Exception as e:  # noqa: BLE001 — yeniden dene, sonra raporla
                hata = repr(e)
        return ad, None, hata

    with ThreadPoolExecutor(4) as ex:
        for ad, veri, bilgi in ex.map(tek, secim.items()):
            if veri is None:
                print(f"✗ {ad}: {bilgi[:150]}")
                continue
            (DIZIN / f"{ad}.json").write_text(json.dumps(veri, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"✓ {ad}: " + ", ".join(f"{k}={len(v)}" for k, v in veri.items() if isinstance(v, list)))


if __name__ == "__main__":
    main()
