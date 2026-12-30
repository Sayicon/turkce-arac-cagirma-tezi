"""Tohumdan öğretmen istemi kurup örnek ürettirme (specs/03).

Sistem istemi sabittir (EVREN önbelleği: tekrarlanan önek kotaya %3 yazılır); tohuma özgü
her şey kullanıcı mesajındadır. Öğretmen yalnız dil boşluklarını doldurur; araç çağrıları
ve sonuçları tohumdan birebir alınır.
"""
import collections
import json

from harness.tools import sema

ISTEM_SURUMU = "p3"

SISTEM = """Sen, küçük bir Türkçe kişisel asistan modelini eğitmek için konuşma verisi yazan bir veri yazarısın.
Sana bir konuşmanın iskeleti verilecek: araç çağrıları ve araç sonuçları ZATEN BELLİ, sen yalnız
istenen metin boşluklarını (kullanıcı mesajları ve asistanın Türkçe mesajları) yazacaksın.

KURALLAR
1. Yalnızca ham, geçerli bir JSON nesnesi döndür. Markdown çiti, açıklama, ön/son metin YAZMA.
2. Yönergede «...» ile gösterilen ifadeleri cümleye AYNEN, ama cümlenin doğal bir parçası olarak koy;
   yalnız Türkçe ek alabilirler (yarın → yarın, Ahmet → Ahmet'le, üç buçuk → üç buçukta). Sözcükleri,
   sayıları, saat biçimini değiştirme. «» işaretleri yalnız sana ifadeyi göstermek içindir: çıktıda
   «, », ' ya da " ile ifade ÇEVİRME. Yönergenin kendisini ("zaman olarak ... olacak") tekrar etme.
   Kullanıcı mesajı, gerçek bir insanın telefonuna yazacağı ya da söyleyeceği bir cümledir.
3. Kullanıcıya iskelette söylenmeyen hiçbir bilgiyi söyletme: saat, tarih, yer, kişi, süre UYDURMA.
   "SÖYLEMİYOR" denen bilgi kullanıcı mesajında hiçbir biçimde geçmemeli (ipucu bile olmamalı).
4. Asistan mesajları yalnız araç sonuçlarına ve konuşmada geçenlere dayanır. Sonuçta olmayan
   tarih, saat, ad, ayrıntı ekleme. Araç sonucu gelmeden bir işin yapıldığını söyleme.
   Asistan bir alternatif önerecekse YALNIZ "sunulan araçlar" listesindeki bir araçla yapılabilecek
   bir şeyi önerebilir (listede reminder_create yoksa hatırlatıcı öneremez; not alma aracı hiç yok).
   Emin değilsen alternatif önerme.
5. Asistan her zaman düzgün, doğal, kısa Türkçe yazar (1-3 cümle). İngilizce sözcük, robotik kalıp,
   "Tabii ki! Size yardımcı olmaktan mutluluk duyarım" türü dolgu yok. Tarihleri "17 Mart Salı",
   saatleri "16:30" biçiminde yazar. Araç adlarını, kimlikleri (ev_123 gibi) ve İngilizce enum
   değerlerini kullanıcıya göstermez.
   Kullanıcı Türkçe karaktersiz ya da küçük harfle yazsa bile ASİSTAN her zaman Türkçe karakterlerle
   (ç, ğ, ı, ö, ş, ü) ve düzgün yazar. Gün adını yalnız araç sonucundaki tarihten çıkar.
6. "kullanici" alanı 3 farklı kullanıcı mesajı içeren bir liste: aynı istek, aynı bilgi, aynı kısıtlar,
   aynı üslup ama farklı söyleyiş. Asistan mesajları üçüne de uyacak şekilde yazılır.

ÖRNEK (yalnız biçim için; içeriği kopyalama)
Şu an: 3 Kasım 2026 Salı 10:15.
1. KULLANICI → "kullanici": Kullanıcı takvimine «göz muayenesi» eklemek istiyor; zaman: «haftaya perşembe» ve «öğleden sonra üç buçuk».
2. ASİSTAN araç çağırır: calendar_create_event({"title": "Göz muayenesi", "start": "2026-11-12T15:30:00+03:00"})
3. ARAÇ SONUCU: {"ok": true, "data": {"event": {"event_id": "ev_204", "title": "Göz muayenesi", "start": "2026-11-12T15:30:00+03:00"}}}
4. ASİSTAN → "son_mesaj": Etkinliğin eklendiğini kısaca bildir.
DOĞRU: {"kullanici": ["haftaya perşembe öğleden sonra üç buçukta göz muayenem var, takvime ekler misin", "Göz muayenemi haftaya perşembe öğleden sonra üç buçuğa yazar mısın?", "takvime yaz: haftaya perşembe öğleden sonra üç buçuk, göz muayenesi"], "son_mesaj": "Göz muayenenizi 12 Kasım Perşembe 15:30'a ekledim."}
YANLIŞ: "Takvimime «göz muayenesi» eklemek istiyorum, zaman olarak «haftaya perşembe» ve «öğleden sonra üç buçuk» olacak."
"""

TON = {"kisa_eksik": "çok kısa, aceleyle yazılmış, eksik cümleler, noktalama az",
       "resmi": "resmî ve kibar", "samimi": "samimi, rahat konuşma dili", "gunluk": "doğal günlük dil"}
YAZIM = {"duzgun": "Türkçe karakterlerle düzgün yazım",
         "turkce_karaktersiz": "Türkçe karakter KULLANMADAN (ç→c, ş→s, ğ→g, ı→i, ö→o, ü→u); «» içindeki ifadeler de böyle",
         "kucuk_harf": "tamamen küçük harf"}
HITAP = {"siz": "asistan kullanıcıya 'siz' diye hitap eder", "sen": "asistan kullanıcıya 'sen' diye hitap eder"}


def ogrenci_sistemi(t: dict) -> str:
    """Öğrenci modelin göreceği sistem istemi (specs/02 §2)."""
    return ("Sen kullanıcının kişisel asistanısın. Türkçe konuş.\n"
            f"Şu an: {t['simdi_metin']} (Europe/Istanbul, +03:00)\n"
            f"Cihaz: {t['hucre']['cihaz']}\n"
            f"Belirsizlikte sor: {'evet' if t['hucre']['ask_when_unsure'] else 'hayır'}")


def arac_adlari(t: dict) -> list[str]:
    """Tohumdaki araçlar: ad (bizim set) ya da tam tanım (v3_cesit)."""
    return [a["function"]["name"] if isinstance(a, dict) else a for a in t["araclar"]]


def ogretmen_istemi(t: dict) -> list[dict]:
    st = t["stil"]
    adlar = arac_adlari(t)
    arac_metin = ", ".join(adlar) if adlar else "yok (araçsız sohbet)"
    satirlar = [
        f"Şu an: {t['simdi_metin']}. Asistanın sunulan araçları: {arac_metin}.",
        f"Kullanıcı mesajlarının üslubu: {TON[st['ton']]}; yazım: {YAZIM[st['yazim']]}. {HITAP[st['hitap']]}.",
        f"Kullanıcının asistana tercihi: belirsizlikte {'SORSUN' if t['hucre']['ask_when_unsure'] else 'SORMASIN, makul varsayımla devam etsin'}.",
        "", "KONUŞMA İSKELETİ:",
    ]
    for i, a in enumerate(t["iskelet"], 1):
        if "slot" in a:
            kim = "KULLANICI" if a["rol"] == "user" else "ASİSTAN"
            satirlar.append(f"{i}. {kim} → \"{a['slot']}\" alanını yaz: {t['yonerge'][a['slot']]}")
        elif "cagrilar" in a:
            for c in a["cagrilar"]:
                satirlar.append(f"{i}. ASİSTAN araç çağırır (yazma, belli): {c['name']}({json.dumps(c['arguments'], ensure_ascii=False)})")
        else:
            satirlar.append(f"{i}. ARAÇ SONUCU (belli): {json.dumps(a['sonuc'], ensure_ascii=False)}")
    alanlar = ['"kullanici": ["...", "...", "..."]'] + [f'"{a["slot"]}": "..."' for a in t["iskelet"][1:] if "slot" in a]
    satirlar += ["", "Çıktı: {" + ", ".join(alanlar) + "}"]
    return [{"role": "system", "content": SISTEM}, {"role": "user", "content": "\n".join(satirlar)}]


def payload(t: dict, model: str, sicaklik: float = 0.9) -> dict:
    return {"model": model, "temperature": sicaklik, "max_tokens": 1500, "thinking": False,
            "response_format": {"type": "json_object"}, "messages": ogretmen_istemi(t)}


def ayristir(content: str | None) -> dict:
    s = (content or "").strip()
    if s.startswith("```"):
        s = s.strip("`").removeprefix("json").strip()
    return json.loads(s)


def ornekler(t: dict, cikti: dict, uretim: dict) -> list[dict]:
    """Öğretmen çıktısı + tohum → her kullanıcı varyantı için bir örnek (specs/03 §4)."""
    terfi = collections.defaultdict(list)
    for d in t["sema_degisiklikleri"]:
        terfi[d["arac"]].append(d["terfi"])
    araclar = [a if isinstance(a, dict) else sema(a, terfi[a]) for a in t["araclar"]]
    sonuc = []
    for vi, kullanici in enumerate(cikti["kullanici"]):
        mesajlar, n, bekleyen = [], 0, []
        for a in t["iskelet"]:
            if a.get("slot") == "kullanici":
                mesajlar.append({"role": "user", "content": kullanici})
            elif "slot" in a:
                mesajlar.append({"role": a["rol"], "content": cikti[a["slot"]]})
            elif "cagrilar" in a:
                cagrilar = []
                for c in a["cagrilar"]:
                    n += 1
                    cagrilar.append({"id": f"c{n}", "type": "function",
                                     "function": {"name": c["name"], "arguments": json.dumps(c["arguments"], ensure_ascii=False)}})
                    bekleyen.append(f"c{n}")
                mesajlar.append({"role": "assistant", "content": None, "tool_calls": cagrilar}
                                | ({"egitim_disi": True} if a.get("egitim_disi") else {}))
            else:
                mesajlar.append({"role": "tool", "tool_call_id": bekleyen.pop(0), "name": a["name"],
                                 "content": json.dumps(a["sonuc"], ensure_ascii=False)})
        sonuc.append({"ornek_id": f"{t['seed_id']}-{vi}", "seed_id": t["seed_id"], "hucre": t["hucre"],
                      "sistem": ogrenci_sistemi(t), "araclar": araclar, "mesajlar": mesajlar,
                      "karar_alanlari": t["karar_alanlari"], "uretim": uretim})
    return sonuc
