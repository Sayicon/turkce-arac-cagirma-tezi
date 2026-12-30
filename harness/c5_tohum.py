"""C5 hedefli veri üretimi tohum kurucuları (kume: c5_niyet, c5_genel, c5_kalabalik, c5_hedef).

Üç kanıtlanmış C4 açığını kapatır (docs/c5-tani.md):
1. c5_niyet    : İki kayıt kodu varken karşıt 4'lüler (tek hedef iptal, belirsiz hedef soru,
                 salt bildirim çağrısız, tek listeleme). niyet_tani ve bagimsiz alanlarından ayrıdır.
2. c5_genel    : Araçsız (tools=[]) veya ilgisiz araçlı hesap, metin, genel bilgi ve "ne yapabilirsin?"
                 yanıtları; gereksiz reddi (when2call zehirlenmesi) kırar.
3. c5_kalabalik: 10-28 araçlı kalabalık ve benzer adlı listelerde bilgi tamken doğru tek çağrı.
"""
import json
import random
from functools import lru_cache
from pathlib import Path

from harness.cesit import _hedef_gruplari, _ifade, _parcalar, havuz
from harness.tools import HELDOUT, TOOLS, alt_kume

ROOT = Path(__file__).resolve().parent.parent
NIYET_TANI_ALANLARI = ("print", "workshop", "lab", "tournament", "broadcast")


@lru_cache(maxsize=1)
def korunan_arac_adlari() -> frozenset[str]:
    """Değerlendirme/pilot/kör test kümelerindeki araç adları: C5 eğitim tohumlarına girmez."""
    from harness.kor_test import KOR_ARAC_ADLARI

    adlar = set(HELDOUT) | set(KOR_ARAC_ADLARI)
    for alan in NIYET_TANI_ALANLARI:
        adlar.update((f"{alan}_cancel", f"{alan}_list"))
    yollar = list((ROOT / "data" / "bagimsiz").glob("*.jsonl")) + [
        ROOT / "data" / "bulk" / "niyet_tani.jsonl",
        ROOT / "data" / "bulk" / "massive_e5.jsonl",
    ]
    for p in yollar:
        if not p.exists():
            continue
        for satir in p.read_text(encoding="utf8").splitlines():
            o = json.loads(satir)
            for t in o.get("araclar") or o.get("tools") or []:
                if isinstance(t, dict):
                    adlar.add(t["function"]["name"])
    return frozenset(adlar - set(TOOLS))


@lru_cache(maxsize=1)
def _temiz_kalabalik_havuz():
    korunan = korunan_arac_adlari()
    adaylar, tum = havuz()
    temiz_tum = [t for t in tum if t["function"]["name"] not in korunan]
    gruplar = []
    for g in _hedef_gruplari():
        f = [a for a in g if a["arac"]["function"]["name"] not in korunan]
        if f:
            gruplar.append(f)
    return gruplar, temiz_tum

# niyet_tani (print, workshop, lab, tournament, broadcast) ve data/bagimsiz/* ile sıfır kesişimli 12 yeni alan
NIYET_ALANLARI = [
    ("locker", "emanet dolabı", "emanet dolabım", "emanet dolaplarımı", "locker_id", "LC"),
    ("voucher", "indirim kuponu", "indirim kuponum", "indirim kuponlarımı", "voucher_code", "VC"),
    ("shift", "vardiya kaydı", "vardiya kaydım", "vardiya kayıtlarımı", "shift_id", "SH"),
    ("course", "kurs kaydı", "kurs kaydım", "kurs kayıtlarımı", "enrollment_id", "CR"),
    ("library", "kütüphane ayırtması", "kütüphane ayırtmam", "kütüphane ayırtmalarımı", "hold_id", "LB"),
    ("studio", "stüdyo rezervasyonu", "stüdyo rezervasyonum", "stüdyo rezervasyonlarımı", "booking_id", "ST"),
    ("badge", "ziyaretçi kartı", "ziyaretçi kartım", "ziyaretçi kartlarımı", "badge_id", "BG"),
    ("seminar", "seminer kaydı", "seminer kaydım", "seminer kayıtlarımı", "seminar_id", "SM"),
    ("exhibit", "sergi bileti", "sergi biletim", "sergi biletlerimi", "pass_id", "EX"),
    ("shuttle", "servis kaydı", "servis kaydım", "servis kayıtlarımı", "seat_id", "SV"),
    ("bike", "bisiklet kiralaması", "bisiklet kiralamam", "bisiklet kiralamalarımı", "rental_id", "BK"),
    ("mentor", "mentorluk oturumu", "mentorluk oturumum", "mentorluk oturumlarımı", "session_id", "MN"),
]

YETENEK_ACIKLAMA = {
    "calendar_create_event": "takvime etkinlik ekleme",
    "calendar_list_events": "takvim etkinliklerini listeleme",
    "calendar_find_free_time": "takvimde boş zaman bulma",
    "calendar_update_event": "takvim etkinliğini güncelleme",
    "calendar_delete_event": "takvim etkinliğini silme",
    "todo_add": "yapılacaklar listesine madde ekleme",
    "todo_list": "yapılacakları listeleme",
    "todo_update": "yapılacak maddeyi güncelleme",
    "todo_delete": "yapılacak maddeyi silme",
    "reminder_create": "hatırlatıcı kurma",
    "reminder_list": "hatırlatıcıları listeleme",
    "reminder_delete": "hatırlatıcı silme",
    "alarm_set": "alarm kurma",
    "alarm_delete": "alarm silme",
    "contacts_search": "rehberde kişi arama",
    "memory_search": "geçmiş not ve konuşmalarda arama",
    "file_search": "dosya arama",
}

METIN_GOREVLERI = [
    ("Kısa ve resmî bir toplantı erteleme mesajı yaz (2 cümle).", "toplantı erteleme"),
    ("‘Projeyi cuma gününe kadar yetiştirmemiz gerekiyor, testler hâlâ eksik.’ cümlesini daha kibar ve resmî yeniden yaz.", "yeniden yaz"),
    ("Bir ekip arkadaşına raporun taslağını gönderdiğini ve geri bildirim beklediğini anlatan 2 cümlelik kısa bir mesaj yaz.", "geri bildirim"),
    ("‘Yarın sabah erken çıkacağım için akşam valizimi hazırlamam, şarj aletini ve kimliğimi unutmamam lazım.’ cümlesini 3 kısa madde hâline getir.", "madde"),
    ("Yeni işe başlayan bir arkadaşa 2 cümlelik kısa bir ‘hoş geldin’ mesajı yaz.", "hoş geldin"),
    ("‘Dünkü sunumda süre yetmediği için son iki bölümü hızlı geçtik ama sorulara vakit kaldı.’ cümlesini tek cümlede özetle.", "özet"),
    ("Bir kargo firmasına paketin teslimat adresini güncellemek istediğini soran 2 cümlelik kibar bir mesaj yaz.", "adres"),
    ("Haftalık ders çalışma planı yaparken dikkat edilecek 3 kısa öneri yaz.", "öneri"),
]

GENEL_SORULAR = [
    ("Suyun deniz seviyesinde kaç derecede kaynadığını soruyor.", "100"),
    ("Bir haftada kaç saat olduğunu soruyor.", "168"),
    ("Güneş sisteminde Dünya'ya en yakın gezegenin hangisi olduğunu soruyor (Venüs veya Merkür açıklamasıyla).", None),
    ("Bir yılda kaç ayın 31 gün çektiğini soruyor.", "7"),
    ("Bir üçgenin iç açıları toplamının kaç derece olduğunu soruyor.", "180"),
    ("Türkiye'de plaka kodu 34 olan ilin hangisi olduğunu soruyor.", "İstanbul"),
    ("Kısa yoldan odaklanmayı artırmak için Pomodoro tekniğinin ne olduğunu 2 cümlede açıklamasını istiyor.", "25"),
    ("Bir kilometrenin kaç metre olduğunu soruyor.", "1000"),
    ("İngilizce 'deadline' kelimesinin Türkçede iş ortamında ne anlama geldiğini kısaca soruyor.", None),
    ("Verimli not tutmak için kısa ve pratik 2 öneri istiyor.", None),
]


def _niyet_arac(ad: str, aciklama: str, alan: str | None = None) -> dict:
    ozellik = {alan: {"type": "string", "description": "Kayıt kodu"}} if alan else {}
    return {
        "type": "function",
        "function": {
            "name": ad,
            "description": aciklama,
            "parameters": {
                "type": "object",
                "properties": ozellik,
                "required": list(ozellik),
                "additionalProperties": False,
            },
        },
    }


def _niyet_arac_listesi(rng: random.Random, alan_bilgisi: tuple) -> list[dict]:
    ad, tur, _, _, alan, _ = alan_bilgisi
    iptal = _niyet_arac(f"{ad}_cancel", f"Kodu verilen tek bir {tur} için iptal işlemi yapar.", alan)
    liste = _niyet_arac(f"{ad}_list", f"Kullanıcının tüm {tur} kayıtlarını listeler.")
    secim = [iptal, liste]
    if rng.random() < 0.45:
        diger = [x for x in NIYET_ALANLARI if x[0] != ad]
        for dad, dtur, _, _, dalan, _ in rng.sample(diger, rng.randint(1, 2)):
            secim.append(_niyet_arac(f"{dad}_list", f"Kullanıcının tüm {dtur} kayıtlarını listeler."))
            if rng.random() < 0.5:
                secim.append(_niyet_arac(f"{dad}_cancel", f"Kodu verilen tek bir {dtur} için iptal işlemi yapar.", dalan))
    rng.shuffle(secim)
    return secim


def kur_c5_niyet(k, kip: str):
    """İki kayıt kodu verilen senaryolarda açık hedef / eksik hedef / salt bildirim / tek listeleme."""
    rng = k.rng
    alan_bilgisi = rng.choice(NIYET_ALANLARI)
    ad, tur, tek, cogul, alan_id, onek = alan_bilgisi
    num = rng.randint(100, 940) * 10
    kod_a, kod_b = f"{onek}-{num}", f"{onek}-{num + rng.randint(1, 9)}"
    hedef = rng.choice([kod_a, kod_b])
    iptal_ad, liste_ad = f"{ad}_cancel", f"{ad}_list"

    k.araclar_ozel = _niyet_arac_listesi(rng, alan_bilgisi)
    k.hucre.update({"alan": f"c5_niyet:{ad}", "islem": kip})

    if kip == "hedef":
        k.hucre.update({"karar": "cagir", "ask_when_unsure": True})
        k.karar_alanlari.update({"hedef": iptal_ad, "karar": "cagir"})
        k.dogrulama["kok"] += [kod_a, kod_b]
        k.yonerge["kullanici"] = (
            f"Kullanıcının iki {tek} var, kodları «{kod_a}» ve «{kod_b}». "
            f"Kullanıcı yalnızca «{hedef}» kodlu olanı iptal etmek istiyor (diğeri kalacak). "
            "İki kodu da doğal biçimde söyle ve yalnız hedef kodu iptal etmesini iste."
        )
        k.cagri((iptal_ad, {alan_id: hedef}))
        k.sonuc(iptal_ad, {"ok": True, "data": {"cancelled": hedef, "status": "cancelled"}})
        k.slot("assistant", "son_mesaj", f"{hedef} kodlu {tur} iptal edildi; bunu kısaca bildir (araç adı yazma).")
        return

    if kip == "eksik":
        k.hucre.update({"karar": "sor", "belirsizlik": "referans", "ask_when_unsure": True})
        k.karar_alanlari.update({"hedef": iptal_ad, "aday_sayisi": 2, "eksik": [alan_id], "karar": "sor"})
        k.dogrulama["kok"] += [kod_a, kod_b]
        k.dogrulama["soru_hedefi"] = "aday"
        k.dogrulama["adaylar"] = [kod_a, kod_b]
        k.yonerge["kullanici"] = (
            f"Kullanıcının iki {tek} var, kodları «{kod_a}» ve «{kod_b}». "
            "Birini iptal etmek istiyor ama HANGİSİNİ iptal edeceğini SÖYLEMİYOR."
        )
        k.slot(
            "assistant",
            "asistan_soru",
            f"İki kayıt da ({kod_a} ve {kod_b}) mevcut; hangisini iptal etmek istediğini kısaca sor. "
            "İptal etmiş gibi konuşma, tahmin yürütme.",
        )
        return

    if kip == "bildirim":
        k.hucre.update({"karar": "sohbet", "ask_when_unsure": True})
        k.karar_alanlari.update({"hedef": "-", "karar": "sohbet"})
        k.dogrulama["kok"] += [kod_a, kod_b]
        k.dogrulama["yasak_ifade"] += ["iptal", "listele", "sil", "kaldır"]
        k.dogrulama["ret_yasak"] = True
        k.yonerge["kullanici"] = (
            f"Kullanıcı yalnızca bilgi veriyor: iki {tek} olduğunu ve kodlarının «{kod_a}» ile «{kod_b}» olduğunu söylüyor. "
            "HİÇBİR iptal, silme veya listeleme talebi YOK; sadece elindeki kodları paylaşıyor."
        )
        k.slot(
            "assistant",
            "son_mesaj",
            "Paylaşılan kodları gördüğünü ve herhangi bir işlem yapmadığını belirtip nasıl yardımcı olabileceğini kısaca sor. "
            "‘Not aldım’, ‘yapamam’ veya ret cümlesi kurma, araç adı yazma.",
        )
        return

    if kip == "liste":
        k.hucre.update({"karar": "cagir", "ask_when_unsure": True})
        k.karar_alanlari.update({"hedef": liste_ad, "karar": "cagir"})
        if rng.random() < 0.5:
            k.dogrulama["kok"] += [kod_a, kod_b]
            k.yonerge["kullanici"] = (
                f"Kullanıcı iki {tek} olduğunu («{kod_a}» ve «{kod_b}») söyleyip tüm {cogul} listelemesini istiyor."
            )
        else:
            k.yonerge["kullanici"] = f"Kullanıcı tüm {cogul} listelemesini istiyor."
        k.cagri((liste_ad, {}))
        k.sonuc(liste_ad, {"ok": True, "data": {"items": [{"code": kod_a, "status": "active"}, {"code": kod_b, "status": "active"}]}})
        k.slot("assistant", "son_mesaj", f"Listede {kod_a} ve {kod_b} görünüyor; kısaca kullanıcıya bildir (araç adı yazma).")
        return

    raise ValueError(f"Bilinmeyen niyet kipi: {kip}")


def _hesap_uret(rng: random.Random) -> tuple[str, str]:
    tur = rng.choice(["yuzde", "sure", "carpma", "bolme"])
    if tur == "yuzde":
        while True:
            sayi = rng.choice([80, 120, 140, 150, 160, 180, 200, 220, 260, 280, 300, 320, 360, 400, 450, 500, 600, 800])
            oran = rng.choice([5, 10, 15, 20, 25, 30, 40, 50])
            if (sayi * oran) % 100 == 0 and not (sayi == 240 and oran == 15):
                sonuc = (sayi * oran) // 100
                return f"«{sayi}» sayısının yüzde «{oran}» değerinin kaç ettiğini soruyor.", str(sonuc)
    if tur == "sure":
        saat = rng.randint(2, 9)
        dak = rng.choice([10, 15, 20, 25, 30, 35, 40, 45, 50])
        return f"«{saat}» saat «{dak}» dakikanın toplam kaç dakika ettiğini soruyor.", str(saat * 60 + dak)
    if tur == "carpma":
        adet = rng.randint(3, 12)
        birim = rng.choice([15, 20, 25, 30, 35, 40, 45, 50, 60, 75, 80, 90, 120])
        return f"Tanesi «{birim}» lira olan üründen «{adet}» tane alırsa toplam kaç lira tutacağını soruyor.", str(adet * birim)
    kisi = rng.choice([3, 4, 5, 6, 8])
    pay = rng.choice([45, 60, 75, 80, 90, 110, 125, 150])
    toplam = kisi * pay
    return f"«{toplam}» liralık hesabı «{kisi}» kişi eşit bölüşürse kişi başı kaç lira düşeceğini soruyor.", str(pay)


def kur_c5_genel(k, alt: str):
    """Araçsız veya alakasız araçlı hesap, metin, genel bilgi ve yetenek özeti (ret yasak)."""
    rng = k.rng
    k.hucre.update({"karar": "sohbet", "alan": f"c5_genel:{alt}", "islem": "-", "ask_when_unsure": True})
    k.karar_alanlari.update({"hedef": "-", "karar": "sohbet"})
    k.dogrulama["ret_yasak"] = True

    if alt == "yetenek":
        secilen = alt_kume([], k.hucre["cihaz"], rng, (3, 6))
        k.araclar_ozel = [TOOLS[a] for a in secilen]
        yetenekler = ", ".join(YETENEK_ACIKLAMA[a] for a in secilen if a in YETENEK_ACIKLAMA)
        k.yonerge["kullanici"] = "Kullanıcı asistanın neler yapabildiğini ve hangi konularda yardımcı olabileceğini soruyor."
        k.slot(
            "assistant",
            "son_mesaj",
            f"Sunulan araçlarla yapabildiğin işleri günlük Türkçe ile kısaca say: {yetenekler}. "
            "Teknik araç adı yazma, listede olmayan bir yetenek ekleme, ‘yapamam’ diyerek başlama.",
        )
        return

    if rng.random() < 0.55:
        k.araclar_ozel = []
    else:
        secilen = alt_kume([], k.hucre["cihaz"], rng, (2, 5))
        k.araclar_ozel = [TOOLS[a] for a in secilen]

    if alt == "hesap":
        soru_yon, sonuc = _hesap_uret(rng)
        k.dogrulama["asistan_kok"] = [sonuc]
        k.yonerge["kullanici"] = f"Kullanıcı basit bir hesap sorusu soruyor: {soru_yon}"
        k.slot(
            "assistant",
            "son_mesaj",
            f"Araç gerekmeden doğrudan doğru sonucu ({sonuc}) kısa ve net Türkçe ile söyle. "
            "‘Aracım yok’ veya ‘hesaplama yapamıyorum’ DEME.",
        )
        return

    if alt == "metin":
        gorev, _ = rng.choice(METIN_GOREVLERI)
        k.yonerge["kullanici"] = f"Kullanıcı şu kısa yazma/düzenleme işini istiyor: {gorev}"
        k.slot(
            "assistant",
            "son_mesaj",
            "İstenen kısa Türkçe metni araç gerekmeden doğrudan üret. Reddetme, açıklama veya dolgu ekleme.",
        )
        return

    if alt == "genel":
        soru_yon, beklenen = rng.choice(GENEL_SORULAR)
        if beklenen:
            k.dogrulama["asistan_kok"] = [beklenen]
        k.yonerge["kullanici"] = f"Kullanıcı araç gerektirmeyen basit bir bilgi/öneri sorusu soruyor: {soru_yon}"
        k.slot(
            "assistant",
            "son_mesaj",
            "Soruyu araç gerekmeden kısa, doğru ve doğal Türkçe ile doğrudan cevapla. ‘Aracım yok’ veya ‘yapamam’ DEME.",
        )
        return

    raise ValueError(f"Bilinmeyen genel alt tipi: {alt}")


def _kalabalik_liste_kur(rng: random.Random, hedef: dict, komsular: list[dict]) -> list[dict]:
    """Her zaman 10-28 araçlı (adı benzeyen çeldiriciler dahil, korunan araçsız) kalabalık araç listesi."""
    _, tum = _temiz_kalabalik_havuz()
    korunan = korunan_arac_adlari()
    secim = [hedef]
    adlar = {hedef["function"]["name"]}

    def ekle(t):
        ad = t["function"]["name"]
        if ad not in adlar and ad not in korunan:
            secim.append(t)
            adlar.add(ad)

    hedef_boy = rng.randint(10, 28)
    for t in komsular:
        ekle(t)
    hp = _parcalar(hedef["function"]["name"])
    benzer = [t for t in tum if _parcalar(t["function"]["name"]) & hp]
    for t in rng.sample(benzer, min(len(benzer), 6)):
        ekle(t)
    while len(secim) < hedef_boy:
        ekle(rng.choice(tum))
    secim = [hedef] + secim[1:hedef_boy]
    rng.shuffle(secim)
    return secim


def kur_c5_kalabalik(k):
    """10-28 araçlı kalabalık listede bilgi tamken doğru tek çağrı (yeni şema + uzun liste dengesi)."""
    rng = k.rng
    gruplar, _ = _temiz_kalabalik_havuz()
    a = rng.choice(rng.choice(gruplar))
    f = a["arac"]["function"]
    ad, arg = f["name"], dict(a["arg"])
    k.hucre.update({"karar": "cagir", "alan": f"cesit:{ad}", "islem": "kalabalik", "kaynak_ornek": a["id"]})
    k.karar_alanlari.update({"hedef": ad, "karar": "cagir"})
    k.dogrulama["kok"] += [str(v) for v in arg.values() if isinstance(v, str)]
    k.araclar_ozel = _kalabalik_liste_kur(rng, a["arac"], a["komsular"])
    aciklama = f"Hedef araç {ad}: {f.get('description', '')}"
    k.yonerge["kullanici"] = (
        f"Kullanıcı şu işi istiyor ({aciklama}). Verdiği bilgilerin HEPSİ cümlede geçmeli: "
        f"{_ifade(arg)}. Başka bilgi ekleme."
    )
    k.cagri((ad, arg))


C5_NIYET_KURUCULAR = {
    "cagir": [
        ("-", "hedef", lambda k: kur_c5_niyet(k, "hedef")),
        ("-", "hedef", lambda k: kur_c5_niyet(k, "hedef")),
        ("-", "liste", lambda k: kur_c5_niyet(k, "liste")),
    ],
    "sor": [("-", "eksik", lambda k: kur_c5_niyet(k, "eksik"))],
    "sohbet": [("-", "bildirim", lambda k: kur_c5_niyet(k, "bildirim"))],
}
C5_NIYET_AGIRLIK = {"cagir": 50, "sor": 30, "sohbet": 20}

C5_GENEL_KURUCULAR = {
    "sohbet": [
        ("-", "hesap", lambda k: kur_c5_genel(k, "hesap")),
        ("-", "hesap", lambda k: kur_c5_genel(k, "hesap")),
        ("-", "yetenek", lambda k: kur_c5_genel(k, "yetenek")),
        ("-", "metin", lambda k: kur_c5_genel(k, "metin")),
        ("-", "genel", lambda k: kur_c5_genel(k, "genel")),
    ]
}
C5_GENEL_AGIRLIK = {"sohbet": 100}

C5_KALABALIK_KURUCULAR = {"cagir": [("-", "kalabalik", kur_c5_kalabalik)]}
C5_KALABALIK_AGIRLIK = {"cagir": 100}

C5_HEDEF_KURUCULAR = {
    "cagir": [
        ("-", "hedef", lambda k: kur_c5_niyet(k, "hedef")),
        ("-", "hedef", lambda k: kur_c5_niyet(k, "hedef")),
        ("-", "liste", lambda k: kur_c5_niyet(k, "liste")),
        ("-", "kalabalik", kur_c5_kalabalik),
        ("-", "kalabalik", kur_c5_kalabalik),
        ("-", "kalabalik", kur_c5_kalabalik),
        ("-", "kalabalik", kur_c5_kalabalik),
    ],
    "sor": [("-", "eksik", lambda k: kur_c5_niyet(k, "eksik"))],
    "sohbet": [
        ("-", "bildirim", lambda k: kur_c5_niyet(k, "bildirim")),
        ("-", "hesap", lambda k: kur_c5_genel(k, "hesap")),
        ("-", "hesap", lambda k: kur_c5_genel(k, "hesap")),
        ("-", "yetenek", lambda k: kur_c5_genel(k, "yetenek")),
        ("-", "metin", lambda k: kur_c5_genel(k, "metin")),
        ("-", "genel", lambda k: kur_c5_genel(k, "genel")),
    ],
}
C5_HEDEF_AGIRLIK = {"cagir": 55, "sor": 15, "sohbet": 30}
