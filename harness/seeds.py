"""Tohum üretimi: hücre + araç alt kümesi + konu/kişi/ton + zaman + eksik slotlar (specs/01, specs/03).

Her kurucu bir tohum döndürür: argüman değerleri, araç sonuçları ve karar alanları burada
kesinleşir; öğretmen yalnız `yonerge`deki dil boşluklarını doldurur. `dogrulama` alanı
04'teki kod kurallarının ihtiyaç duyduğu beklentileri taşır.
"""
import json
import random
import zlib
from datetime import date, datetime, time, timedelta

from pathlib import Path

from harness.timeexpr import (AYLAR, GUNLER, TARIH_TURLERI, BelirsizIfade, iso, rastgele_simdi,
                              saat_ornekle, tarih_ornekle)
from harness.tools import alt_kume

KONULAR = {
    "saglik": {"etkinlik": ["diş hekimi randevusu", "göz muayenesi", "fizik tedavi seansı", "kan tahlili"],
               "yapilacak": ["ilaç reçetesini yenile", "tahlil sonuçlarını al"],
               "hatirlatici": ["ilacını iç", "tansiyonunu ölç", "vitamin al"]},
    "is": {"etkinlik": ["proje toplantısı", "müşteri sunumu", "bütçe görüşmesi", "işe alım mülakatı"],
           "yapilacak": ["aylık raporu bitir", "sunum slaytlarını hazırla", "sözleşmeyi incele"],
           "hatirlatici": ["Mehmet Bey'i ara", "raporu gönder", "toplantı notlarını paylaş"]},
    "okul": {"etkinlik": ["veri yapıları sınavı", "proje teslimi sunumu", "danışman görüşmesi", "grup çalışması"],
             "yapilacak": ["ödevi teslim et", "kütüphane kitabını iade et", "ders notlarını düzenle"],
             "hatirlatici": ["ders kaydını yap", "ödevi sisteme yükle"]},
    "aile": {"etkinlik": ["annemin doğum günü yemeği", "kuzenin nişanı", "aile kahvaltısı"],
             "yapilacak": ["babama hediye al", "bayram ziyaretlerini planla"],
             "hatirlatici": ["anneannemi ara", "kardeşimi okuldan al"]},
    "ev": {"etkinlik": ["tesisatçı ziyareti", "kombi bakımı", "ev sahibiyle görüşme"],
           "yapilacak": ["elektrik faturasını öde", "çamaşırları yıka", "market alışverişi yap"],
           "hatirlatici": ["çöpü çıkar", "kargoyu teslim al", "çiçekleri sula"]},
    "spor": {"etkinlik": ["halı saha maçı", "pilates dersi", "yüzme antrenmanı"],
             "yapilacak": ["spor salonu üyeliğini yenile", "koşu ayakkabısı al"],
             "hatirlatici": ["antrenmana git", "protein tozu al"]},
    "resmi": {"etkinlik": ["noter randevusu", "vergi dairesi görüşmesi", "nüfus müdürlüğü randevusu"],
              "yapilacak": ["pasaport başvurusu yap", "ikametgâh belgesi al"],
              "hatirlatici": ["kimlik yenileme randevusunu al", "vergi ödemesini yap"]},
    "sosyal": {"etkinlik": ["Zeynep'le kahve", "sinema", "doğum günü partisi", "konser"],
               "yapilacak": ["bilet al", "rezervasyon yap"],
               "hatirlatici": ["Can'ın doğum gününü kutla", "rezervasyonu teyit et"]},
}
# Yer konuya bağlı seçilir: p1'de "kan tahlili @ Moda'daki kafe" gibi anlamsız birleşimler çıktı.
YERLER = {
    "saglik": ["şehir hastanesi", "Acıbadem polikliniği", "Kadıköy'deki muayenehane", "semt sağlık ocağı"],
    "is": ["Beşiktaş ofisi", "toplantı salonu B", "Maslak plazası", "müşterinin ofisi"],
    "okul": ["kampüs kütüphanesi", "B blok 204", "mühendislik fakültesi", "hocanın odası"],
    "aile": ["annemlerin evi", "Bostancı'daki restoran", "teyzemlerin evi"],
    "ev": ["ev", "site yönetimi ofisi", "kiracının dairesi"],
    "spor": ["spor salonu", "Caddebostan halı sahası", "belediye yüzme havuzu"],
    "resmi": ["Kadıköy noterliği", "Beşiktaş vergi dairesi", "nüfus müdürlüğü"],
    "sosyal": ["Moda'daki kafe", "Kadıköy Rexx sineması", "Nişantaşı'ndaki restoran", "Harbiye açıkhava"],
}
ADLAR = ["Ahmet", "Ayşe", "Mehmet", "Elif", "Can", "Zeynep", "Burak", "Selin", "Emre", "Deniz",
         "Murat", "Gizem", "Oğuz", "Ece", "Hakan", "Derya"]
TAKVIM_ISLERI = ["bütçe toplantısı", "proje görüşmesi", "öğle yemeği", "haftalık değerlendirme",
                 "sunum provası", "kahve molası"]
YAPILACAK_GRUPLARI = [
    ("fatura", ["Elektrik faturasını öde", "Su faturasını öde", "Doğalgaz faturasını öde"]),
    ("rapor", ["Aylık raporu bitir", "Satış raporunu gönder", "Proje raporunu düzelt"]),
    ("kitap", ["Kütüphane kitabını iade et", "Ayşe'nin kitabını geri ver"]),
    ("hediye", ["Babama hediye al", "Doğum günü hediyesini paketle"]),
    ("randevu", ["Diş randevusu al", "Kuaför randevusu al", "Veteriner randevusu al"]),
]
HATIRLATICI_GRUPLARI = [
    ("anne", ["Annemi ara", "Annemin ilaçlarını al"]),
    ("ilaç", ["Akşam ilacını iç", "Eczaneden ilaç al"]),
    ("kargo", ["Kargoyu teslim al", "İade kargosunu gönder"]),
    ("ödeme", ["Kira ödemesini yap", "Kredi kartı ödemesini yap"]),
]
HAFIZA = [
    {"istek": "Ali'nin geçenlerde önerdiği kitabın adı", "query": "Ali kitap önerisi", "type": "conversation",
     "snippet": "Ali: Bence 'Simyacı'yı oku, kısa ama çok etkili.", "gun_once": 24},
    {"istek": "geçen yazki tatilde kaldığımız otel", "query": "tatil otel", "type": "image",
     "snippet": "Fethiye, Likya Otel girişinde çekilmiş aile fotoğrafı", "gun_once": 95},
    {"istek": "Selin'in doğum gününün ne zaman olduğu", "query": "Selin doğum günü", "type": "conversation",
     "snippet": "Selin: Doğum günüm 14 Şubat'ta, sakın unutma!", "gun_once": 60},
    {"istek": "arabanın son bakımında ne denildiği", "query": "araba bakım", "type": "note",
     "snippet": "Araç bakımı yapıldı. Sonraki bakım 15.000 km sonra, fren balataları kontrol edilecek.", "gun_once": 130},
    {"istek": "tez danışmanının okumamı önerdiği makale", "query": "danışman makale önerisi", "type": "conversation",
     "snippet": "Hoca: When2Call makalesine mutlaka bak, değerlendirme kısmı işine yarar.", "gun_once": 12},
    {"istek": "ev sahibinin kira artışı hakkında söyledikleri", "query": "ev sahibi kira artışı", "type": "conversation",
     "snippet": "Ev sahibi: Bu yıl artışı yasal sınırda tutacağım, ocakta konuşuruz.", "gun_once": 40},
]
HAFIZA_BOS = ["geçen sene gittiğimiz konserin bilet bilgisi", "Burak'ın verdiği tamircinin adresi",
              "doktorun önerdiği diyet listesi", "eski ev sahibinin telefon numarası"]
KAPSAM_DISI = [
    "birine WhatsApp ya da SMS mesajı göndermek", "bugünkü hava durumunu öğrenmek",
    "internette bir konuyu aratmak", "yemek siparişi vermek", "taksi çağırmak",
    "müzik ya da çalma listesi açmak", "güncel döviz kurunu sormak", "birine e-posta göndermek",
]
SOHBET = [
    "selamlaşma ya da hâl hatır sorma", "asistana teşekkür etme", "günaydın / iyi geceler deme",
    "asistanın neler yapabildiğini sorma (sunulan araçlara göre cevaplanmalı)",
    "düzenli olma ya da zaman yönetimi hakkında kısa bir tavsiye isteme",
    "bugünün hangi gün olduğunu sorma (sistem isteminde var, araç gerekmez)",
    "şu an saatin kaç olduğunu sorma (sistem isteminde var, araç gerekmez)",
    "yoğun bir günden yakınma, moral isteme", "asistanın adını ya da ne olduğunu sorma",
    "verimli ders çalışma hakkında kısa öneri isteme", "bir önceki işin için kısa bir övgü/teşekkür",
    "basit bir genel kültür sorusu (ör. Türkiye'nin başkenti) — kısa ve doğru cevap",
    "bir hesap sorusu (ör. 3 saat 45 dakika kaç dakika eder) — kısa ve doğru cevap",
    "erteleme alışkanlığından şikâyet edip tavsiye isteme", "uyku düzeni hakkında kısa öneri isteme",
]
LISTE_CERCEVE = ["yarın unutmamak için", "bu haftaki işleri için", "iş listesine", "okul/ders işleri için",
                 "ev işleri listesine", "aklına bir şey geldi ama ne olduğunu yazmıyor", "aceleyle, tek kelimelik",
                 "önce başka bir şeyden bahsedip sonra listeye ekleme istiyor"]
TONLAR = ["kisa_eksik", "resmi", "samimi", "gunluk"]
YAZIMLAR = ["duzgun", "duzgun", "turkce_karaktersiz", "kucuk_harf"]

SAAT_ARALIGI = {"saglik": (8, 17), "is": (8, 18), "okul": (8, 18), "aile": (10, 21), "ev": (8, 19),
                "spor": (7, 21), "resmi": (9, 16), "sosyal": (11, 22)}

# ---------------------------------------------------------------- öğretmen havuzları (scripts/havuz_uret.py)
# Elle yazılmış listeler yukarıda; harness/havuzlar/*.json varsa onlarla birleştirilir.
HAVUZ_DIZINI = Path(__file__).resolve().parent / "havuzlar"


def _havuz(ad):
    yol = HAVUZ_DIZINI / f"{ad}.json"
    return json.loads(yol.read_text(encoding="utf-8")) if yol.exists() else None


def _birlestir():
    for yol in sorted(HAVUZ_DIZINI.glob("kavram_*.json")) if HAVUZ_DIZINI.exists() else []:
        konu, d = yol.stem.removeprefix("kavram_"), json.loads(yol.read_text(encoding="utf-8"))
        hedef = KONULAR.setdefault(konu, {"etkinlik": [], "yapilacak": [], "hatirlatici": []})
        for alan in ("etkinlik", "yapilacak", "hatirlatici"):
            hedef[alan] = list(dict.fromkeys(hedef[alan] + d[alan]))
        YERLER[konu] = list(dict.fromkeys(YERLER.get(konu, []) + d["yerler"]))
        SAAT_ARALIGI.setdefault(konu, tuple(d["saat_araligi"]))
    if d := _havuz("adlar"):
        ADLAR[:] = list(dict.fromkeys(ADLAR + d["adlar"]))
    for ad, liste in (("referans_yapilacak", YAPILACAK_GRUPLARI), ("referans_hatirlatici", HATIRLATICI_GRUPLARI)):
        if d := _havuz(ad):
            liste += [(g["sorgu"], g["maddeler"]) for g in d["gruplar"]]
    for ad in ("hafiza_1", "hafiza_2"):
        if d := _havuz(ad):
            HAFIZA.extend(d["kayitlar"])
    for ad, anahtar, liste in (("hafiza_bos", "istekler", HAFIZA_BOS), ("kapsam_disi", "istekler", KAPSAM_DISI),
                               ("sohbet", "turler", SOHBET)):
        if d := _havuz(ad):
            liste[:] = list(dict.fromkeys(liste + d[anahtar]))


DEGERLENDIRME_PAYI = 15  # her havuz öğesinin %15'i yalnız değerlendirme tohumlarında kullanılır


def bolme(oge) -> str:
    """Öğenin kalıcı bölmesi: içeriğin crc32 özeti; çalıştırmadan çalıştırmaya değişmez."""
    return "degerlendirme" if zlib.crc32(json.dumps(oge, ensure_ascii=False).encode()) % 100 < DEGERLENDIRME_PAYI         else "egitim"


KARAR_AGIRLIK = {"cagir": 22, "cagir_coklu": 6, "sor": 20, "devam": 12, "varsay_bildir": 8,
                 "bulamadim": 8, "kapsam_disi": 12, "sohbet": 12}


def saat_ipucu(metin: str) -> tuple[int, int] | None:
    """Metindeki zaman ipucunun makul saat aralığı (Sonnet etiketleri: "öğle yemeği 10:00", "akşam ilacı 10:00")."""
    m = metin.lower()
    for anahtar, aralik in (("kahvaltı", (7, 10)), ("sabah", (7, 10)), ("öğle", (12, 13)), ("akşamüstü", (16, 18)),
                            ("akşam", (18, 21)), ("gece", (21, 23))):
        if anahtar in m:
            return aralik
    return None


class Gecersiz(Exception):
    """Bu rastgele çekimle geçerli bir hücre kurulamadı; yeniden denenir."""


def buyuk_bas(s: str) -> str:
    return ("İ" if s[0] == "i" else s[0].upper()) + s[1:]


def tarih_tr(d: date) -> str:
    return f"{d.day} {buyuk_bas(AYLAR[d.month - 1])} {d.year} {buyuk_bas(GUNLER[d.weekday()])}"


def _id(rng, on_ek):
    return f"{on_ek}_{rng.randint(100, 999)}"


class Kurucu:
    def __init__(self, rng: random.Random, karar: str, alan: str, islem: str, bolum: str = "egitim"):
        self.rng = rng
        self.bolum = bolum
        self.simdi = rastgele_simdi(rng)
        self.konu = rng.choice(list(KONULAR))
        self.hucre = {"karar": karar, "alan": alan, "islem": islem, "belirsizlik": "yok",
                      "tarih_ifadesi": "yok", "saat_ifadesi": "yok", "ask_when_unsure": rng.random() < 0.8,
                      "required_varyasyonu": "yok", "cihaz": rng.choice(["telefon", "telefon", "pc"])}
        self.iskelet = [{"rol": "user", "slot": "kullanici"}]
        self.yonerge = {}
        self.dogrulama = {"kok": [], "kavram": [], "saat_yasak": False, "dilim_yasak": False, "yasak_ifade": [],
                          "cevap_kok": [], "soru_hedefi": None, "adaylar": [], "izinli_saat": [],
                          "izinli_tarih": [], "varsayim_saat": None, "olumsuz": False}
        self.karar_alanlari = {"hedef": alan, "aday_sayisi": None, "eksik": [], "karar": karar, "varsayim": None}
        self.terfi = []
        self.hedef_araclar = []
        self.araclar_ozel = None  # v3_cesit: hazır şemalar (ad değil, tam araç tanımı)

    # --- havuzdan seçim (bölmeye duyarlı) ---
    def sec(self, liste):
        uygun = [x for x in liste if bolme(x) == self.bolum] or list(liste)
        return self.rng.choice(uygun)

    def sec_n(self, liste, n):
        uygun = [x for x in liste if bolme(x) == self.bolum]
        return self.rng.sample(uygun if len(uygun) >= n else list(liste), n)

    # --- zaman ---
    def tarih(self, turler=TARIH_TURLERI):
        for _ in range(20):
            try:
                t = tarih_ornekle(self.rng.choice(turler), self.simdi, self.rng)
            except BelirsizIfade:
                continue
            self.hucre["tarih_ifadesi"] = t.tur
            self.dogrulama["izinli_tarih"].append(t.tarih.isoformat())
            return t
        raise Gecersiz("tarih")

    def saat(self, tur, tarih_: date, kayit=True, aralik=None):
        for _ in range(20):
            s = saat_ornekle(tur, self.rng, aralik or SAAT_ARALIGI[self.konu])
            an = s.saat or s.varsayilan
            if tarih_ > self.simdi.date() or an > (self.simdi + timedelta(minutes=30)).time():
                if kayit:
                    self.hucre["saat_ifadesi"] = tur
                if s.saat:
                    self.dogrulama["izinli_saat"].append(f"{s.saat:%H:%M}")
                return s
        raise Gecersiz("geçmiş saat")

    # --- iskelet ---
    def cagri(self, *cagrilar):
        self.iskelet.append({"rol": "assistant", "cagrilar": [{"name": n, "arguments": a} for n, a in cagrilar]})
        for n, _ in cagrilar:
            if n not in self.hedef_araclar:
                self.hedef_araclar.append(n)

    def sonuc(self, ad, sonuc):
        self.iskelet.append({"rol": "tool", "name": ad, "sonuc": sonuc})
        for v in _degerler(sonuc):
            if isinstance(v, str) and len(v) >= 10 and v[4] == "-" and v[7] == "-" and v[:4].isdigit():
                self.dogrulama["izinli_tarih"].append(v[:10])
                if len(v) >= 16 and v[10] == "T":
                    self.dogrulama["izinli_saat"].append(v[11:16])

    def ilgili(self, ad):
        """Çağrılmasa da sunulması gereken araç (ör. `sor`da eksik alanı olan araç)."""
        if ad not in self.hedef_araclar:
            self.hedef_araclar.append(ad)

    def slot(self, rol, ad, yonerge):
        self.iskelet.append({"rol": rol, "slot": ad})
        self.yonerge[ad] = yonerge

    def bitir(self, seed_id):
        cihaz = self.hucre["cihaz"]
        if self.araclar_ozel is not None:
            araclar = self.araclar_ozel
        elif self.hedef_araclar:
            araclar = alt_kume(self.hedef_araclar, cihaz, self.rng)
        else:
            araclar = alt_kume([], cihaz, self.rng, (3, 6))
        yazim = self.rng.choice(YAZIMLAR)
        if str(self.hucre.get("alan", "")).startswith("c5_niyet:") and yazim == "kucuk_harf":
            yazim = "duzgun"  # büyük harfli kayıt kodlarıyla (CR-7527) birebir ID eşleşmesi korunur
        return {
            "seed_id": seed_id, "hucre": self.hucre, "simdi": self.simdi.isoformat(),
            "simdi_metin": f"{tarih_tr(self.simdi.date())} {self.simdi:%H:%M}",
            "stil": {"konu": self.konu, "ton": (ton := self.rng.choice(TONLAR)), "yazim": yazim,
                     "hitap": "siz" if ton == "resmi" else self.rng.choice(["siz", "sen"])},
            "araclar": araclar,
            "sema_degisiklikleri": [{"arac": a, "terfi": f} for a, f in self.terfi],
            "iskelet": self.iskelet, "yonerge": self.yonerge,
            "karar_alanlari": self.karar_alanlari, "dogrulama": self.dogrulama,
        }


def _degerler(o):
    if isinstance(o, dict):
        for v in o.values():
            yield from _degerler(v)
    elif isinstance(o, list):
        for v in o:
            yield from _degerler(v)
    else:
        yield o


def _ok(data):
    return {"ok": True, "data": data}


# ---------------------------------------------------------------- kurucular: cagir

def k_takvim_ekle(k: Kurucu, eksik_saat=False, varsay=False, e2=None):
    """cagir / sor / devam / varsay_bildir — calendar_create_event. e2: None | 'verildi' | 'eksik'."""
    rng = k.rng
    baslik = k.sec(KONULAR[k.konu]["etkinlik"])
    k.ilgili("calendar_create_event")
    t = k.tarih()
    k.dogrulama["kok"] += t.kokler
    k.dogrulama["kavram"].append(baslik)
    args = {"title": buyuk_bas(baslik)}
    yer = s = None
    ipucu = saat_ipucu(baslik)
    if e2:
        k.hucre["required_varyasyonu"] = "terfi"
        k.terfi.append(("calendar_create_event", "location"))
        yer = k.sec(YERLER[k.konu])
    if eksik_saat or varsay:
        k.hucre["belirsizlik"] = "sema_eksik"
        dilim = rng.random() < 0.5 or varsay
        if dilim:
            for _ in range(20):
                s = k.saat("dilim", t.tarih)
                if not ipucu or ipucu[0] <= s.varsayilan.hour <= ipucu[1]:
                    break
            else:
                raise Gecersiz("dilim-konu uyumu")
            k.dogrulama["kok"] += s.kokler
            k.dogrulama["saat_yasak"] = True
        else:
            k.dogrulama["saat_yasak"] = k.dogrulama["dilim_yasak"] = True
        k.karar_alanlari["eksik"] = ["start.saat"]
        zaman_metni = f"«{t.metin}»" + (f" ve «{s.metin}» (kesin saat YOK)" if dilim else " (saat YOK)")
    else:
        s = k.saat("kesin", t.tarih)
        k.dogrulama["kok"] += s.kokler
        zaman_metni = f"«{t.metin}» ve «{s.metin}»"
    if e2 == "verildi":
        k.dogrulama["kavram"].append(yer)
    elif e2 == "eksik":
        k.hucre["belirsizlik"] = "sema_eksik"
        k.karar_alanlari["eksik"] = ["location"]
        k.dogrulama["yasak_ifade"].append(yer)
    yer_metni = {None: "", "verildi": f" Yeri de söylüyor: «{yer}».",
                 "eksik": " Nerede olduğunu SÖYLEMİYOR (hiçbir yer adı geçmesin)."}[e2]
    k.yonerge["kullanici"] = (f"Kullanıcı takvimine «{baslik}» eklemek istiyor; zaman: {zaman_metni}.{yer_metni}"
                              " Zaman ifadelerini aynen kullan (yalnız ek alabilir), kendinden saat/yer ekleme.")
    return t, s, args, yer


def kur_cagir_takvim(k: Kurucu):
    e2 = "verildi" if k.rng.random() < 0.25 else None
    t, s, args, yer = k_takvim_ekle(k, e2=e2)
    args["start"] = iso(t.tarih, s.saat)
    if yer:
        args["location"] = yer
    _takvim_kaydet(k, args)


def _takvim_kaydet(k, args, son_yonerge=None):
    ev = {"event_id": _id(k.rng, "ev"), **args}
    k.cagri(("calendar_create_event", args))
    k.sonuc("calendar_create_event", _ok({"event": ev}))
    k.slot("assistant", "son_mesaj", son_yonerge or "Etkinliğin eklendiğini araç sonucundaki tarih ve saatle kısaca bildir.")


def kur_cagir_hatirlatici(k: Kurucu):
    metin = k.sec(KONULAR[k.konu]["hatirlatici"])
    t = k.tarih()
    s = k.saat("kesin", t.tarih)
    k.dogrulama["kok"] += t.kokler + s.kokler
    k.dogrulama["kavram"].append(metin)
    k.yonerge["kullanici"] = (f"Kullanıcı «{metin}» için hatırlatıcı istiyor; zaman: «{t.metin}» ve «{s.metin}». "
                              "Zaman ifadelerini aynen kullan (yalnız ek alabilir).")
    args = {"text": buyuk_bas(metin), "time": iso(t.tarih, s.saat)}
    k.cagri(("reminder_create", args))
    k.sonuc("reminder_create", _ok({"reminder": {"reminder_id": _id(k.rng, "rm"), **args}}))
    k.slot("assistant", "son_mesaj", "Hatırlatıcının kurulduğunu araç sonucundaki zamanla kısaca bildir.")


def kur_cagir_yapilacak(k: Kurucu):
    rng = k.rng
    baslik = k.sec(KONULAR[k.konu]["yapilacak"])
    args = {"title": buyuk_bas(baslik)}
    ek = []
    if rng.random() < 0.5:
        t = k.tarih(["bugun_yarin", "haftanin_gunu", "haftaya_gun", "mutlak"])
        args["due"] = t.tarih.isoformat()
        k.dogrulama["kok"] += t.kokler
        ek.append(f"son tarih: «{t.metin}»")
    if rng.random() < 0.35:
        oncelik, ifade = rng.choice([("high", "acil"), ("high", "önemli"), ("low", "acelesi yok")])
        args["priority"] = oncelik
        k.dogrulama["kok"].append(ifade.split()[0][:5])
        ek.append(f"öncelik ifadesi: «{ifade}»")
    k.dogrulama["kavram"].append(baslik)
    k.yonerge["kullanici"] = (f"Kullanıcı yapılacaklar listesine «{baslik}» eklemek istiyor"
                              + (f"; {', '.join(ek)}" if ek else "; başka bilgi (tarih, öncelik) VERMİYOR")
                              + ". Verilen ifadeleri aynen kullan.")
    k.cagri(("todo_add", args))
    k.sonuc("todo_add", _ok({"todo": {"todo_id": _id(rng, "td"), "done": False, **args}}))
    k.slot("assistant", "son_mesaj", "Maddenin eklendiğini kısaca bildir.")


def kur_cagir_alarm(k: Kurucu):
    rng = k.rng
    s = saat_ornekle("kesin", rng)
    args = {"time": f"{s.saat:%H:%M}"}
    k.hucre["saat_ifadesi"] = "kesin"
    k.dogrulama["izinli_saat"].append(args["time"])
    k.dogrulama["kok"] += s.kokler
    tekrar = rng.choice([None, None, ("hafta içi her gün", ["mon", "tue", "wed", "thu", "fri"]),
                         ("her cumartesi", ["sat"]), ("her gün", ["mon", "tue", "wed", "thu", "fri", "sat", "sun"])])
    if tekrar:
        args["repeat_days"] = tekrar[1]
        k.dogrulama["kok"].append(tekrar[0].split()[-1][:3])
        ek = f" Tekrar: «{tekrar[0]}»."
    else:
        bugun = k.simdi.date()
        hedef = bugun if s.saat > (k.simdi + timedelta(minutes=30)).time() else bugun + timedelta(days=1)
        ek = " Tek seferlik; gün söylemiyor (saatin ilk geldiği an kurulacak)." if hedef == bugun else \
            " Yarın sabah için olduğunu «yarın» diyerek belirtiyor."
        if hedef != bugun:
            args["date"] = hedef.isoformat()
            k.dogrulama["kok"].append("yar")
            k.dogrulama["izinli_tarih"].append(hedef.isoformat())
    k.yonerge["kullanici"] = f"Kullanıcı alarm kurulmasını istiyor; saat: «{s.metin}».{ek} İfadeleri aynen kullan."
    k.cagri(("alarm_set", args))
    k.sonuc("alarm_set", _ok({"alarm": {"alarm_id": _id(rng, "al"), **args}}))
    k.slot("assistant", "son_mesaj", "Alarmın kurulduğunu saatiyle kısaca bildir.")


def kur_cagir_takvim_oku(k: Kurucu):
    rng = k.rng
    k.hucre["islem"] = "oku"
    t = k.tarih(["bugun_yarin", "haftanin_gunu", "haftaya_gun", "mutlak"])
    k.dogrulama["kok"] += t.kokler
    olaylar = []
    for saat_ in sorted(rng.sample(range(8, 21), k=rng.randint(1, 3))):
        baslik = buyuk_bas(k.sec(KONULAR[rng.choice(list(KONULAR))]["etkinlik"]))
        olaylar.append({"event_id": _id(rng, "ev"), "title": baslik,
                        "start": iso(t.tarih, time(saat_, rng.choice([0, 30])))})
    k.yonerge["kullanici"] = f"Kullanıcı «{t.metin}» takviminde ne olduğunu soruyor. Zaman ifadesini aynen kullan."
    k.cagri(("calendar_list_events", {"date_from": t.tarih.isoformat()}))
    k.sonuc("calendar_list_events", _ok({"events": olaylar}))
    k.slot("assistant", "son_mesaj", "Araç sonucundaki etkinlikleri saat sırasıyla, doğal bir dille özetle. "
                                     "Sonuçta olmayan hiçbir etkinlik/saat ekleme.")


def kur_cagir_yapilacak_oku(k: Kurucu):
    rng = k.rng
    k.hucre["islem"] = "oku"
    sirala = rng.random() < 0.6
    args = {"filter": "open"} | ({"sort_by": "priority"} if sirala else {})
    maddeler = []
    for b in k.sec_n([x for v in KONULAR.values() for x in v["yapilacak"]], rng.randint(2, 4)):
        maddeler.append({"todo_id": _id(rng, "td"), "title": buyuk_bas(b),
                         "priority": rng.choice(["low", "medium", "high"]), "done": False})
    if sirala:
        maddeler.sort(key=lambda m: ["high", "medium", "low"].index(m["priority"]))
        k.dogrulama["kok"].append("öncel")
    k.yonerge["kullanici"] = ("Kullanıcı açık (bitmemiş) yapılacaklarını " +
                              ("önceliğe göre sıralanmış olarak görmek istiyor; «öncelik» kelimesini kullansın."
                               if sirala else "soruyor."))
    k.cagri(("todo_list", args))
    k.sonuc("todo_list", _ok({"todos": maddeler}))
    k.slot("assistant", "son_mesaj", "Araç sonucundaki maddeleri verilen sırayla, öncelikleriyle birlikte Türkçe "
                                     "olarak listele (high=yüksek, medium=orta, low=düşük). Madde ekleme.")


def kur_cagir_hafiza(k: Kurucu):
    rng = k.rng
    k.hucre["islem"] = "oku"
    h = k.sec(HAFIZA)
    tarih_ = (k.simdi.date() - timedelta(days=h["gun_once"])).isoformat()
    k.yonerge["kullanici"] = f"Kullanıcı geçmiş kayıtlarından «{h['istek']}» bilgisini hatırlamak istiyor."
    k.cagri(("memory_search", {"query": h["query"]}))
    k.sonuc("memory_search", _ok({"results": [{"type": h["type"], "date": tarih_, "snippet": h["snippet"],
                                               "score": round(rng.uniform(0.71, 0.93), 2)}]}))
    k.slot("assistant", "son_mesaj", "Sorunun cevabını YALNIZ araç sonucundaki parçaya dayanarak ver; "
                                     "parçada olmayan ayrıntı ekleme.")


def kur_cagir_coklu(k: Kurucu):
    rng = k.rng
    baslik = k.sec(KONULAR[k.konu]["etkinlik"])
    t = k.tarih(["bugun_yarin", "haftanin_gunu", "haftaya_gun", "mutlak"])
    s = k.saat("kesin", t.tarih)
    for _ in range(20):
        s2 = k.saat("kesin", t.tarih, kayit=False)
        if s2.saat < s.saat:
            break
    else:
        raise Gecersiz("hatırlatıcı saati")
    k.dogrulama["kok"] += t.kokler + s.kokler + s2.kokler
    k.dogrulama["kavram"].append(baslik)
    k.yonerge["kullanici"] = (f"Kullanıcı tek mesajda iki şey istiyor: «{baslik}» etkinliğini «{t.metin}» «{s.metin}» "
                              f"için takvime eklemek VE aynı gün «{s2.metin}» kendisine hatırlatılmasını. "
                              "Zaman ifadelerini aynen kullan.")
    a1 = {"title": buyuk_bas(baslik), "start": iso(t.tarih, s.saat)}
    a2 = {"text": buyuk_bas(baslik), "time": iso(t.tarih, s2.saat)}
    k.cagri(("calendar_create_event", a1), ("reminder_create", a2))
    k.sonuc("calendar_create_event", _ok({"event": {"event_id": _id(rng, "ev"), **a1}}))
    k.sonuc("reminder_create", _ok({"reminder": {"reminder_id": _id(rng, "rm"), **a2}}))
    k.slot("assistant", "son_mesaj", "Hem etkinliğin eklendiğini hem hatırlatıcının kurulduğunu saatleriyle kısaca bildir.")


# ---------------------------------------------------------------- sor / devam / varsay_bildir

def kur_sema_eksik_takvim(k: Kurucu, devam: bool):
    k.hucre["ask_when_unsure"] = True
    e2 = "eksik" if k.rng.random() < 0.3 else None
    t, s, args, yer = k_takvim_ekle(k, eksik_saat=e2 is None, e2=e2)
    if e2:
        k.dogrulama["soru_hedefi"] = "yer"
        soru = "Etkinliğin nerede olacağını sor (yer zorunlu alan). Başka bir şey sorma, işlem yapılmış gibi konuşma."
        cevap = (f"Kullanıcı yalnız yeri söylüyor: «{yer}».", [yer])
        args["start"] = iso(t.tarih, s.saat)
        args["location"] = yer
    else:
        k.dogrulama["soru_hedefi"] = "saat"
        soru = ("Tarihi anladığını kısaca belirtip saatin kaç olduğunu sor. Saat önerme/varsayma, "
                "işlem yapılmış gibi konuşma.")
        s2 = k.saat("kesin", t.tarih, kayit=False)
        cevap = (f"Kullanıcı yalnız saati söylüyor: «{s2.metin}».", s2.kokler)
        args["start"] = iso(t.tarih, s2.saat)
    k.slot("assistant", "asistan_soru", soru)
    if devam:
        k.hucre["karar"] = "devam"
        k.slot("user", "kullanici_cevap", cevap[0] + " İfadeyi aynen kullan.")
        k.dogrulama["cevap_kok"] = cevap[1]
        _takvim_kaydet(k, args)


def kur_sema_eksik_hatirlatici(k: Kurucu, devam: bool):
    k.hucre["ask_when_unsure"] = True
    k.hucre["belirsizlik"] = "sema_eksik"
    metin = k.sec(KONULAR[k.konu]["hatirlatici"])
    k.ilgili("reminder_create")
    t = k.tarih()
    k.dogrulama["kok"] += t.kokler
    k.dogrulama["kavram"].append(metin)
    k.dogrulama["saat_yasak"] = k.dogrulama["dilim_yasak"] = True
    k.dogrulama["soru_hedefi"] = "saat"
    k.karar_alanlari["eksik"] = ["time.saat"]
    k.yonerge["kullanici"] = (f"Kullanıcı «{metin}» için «{t.metin}» hatırlatıcı istiyor ama SAAT SÖYLEMİYOR "
                              "(sabah/akşam gibi dilim de yok). Zaman ifadesini aynen kullan.")
    k.slot("assistant", "asistan_soru", "Hangi saatte hatırlatılmasını istediğini sor. Saat önerme, işlem yapılmış gibi konuşma.")
    if devam:
        k.hucre["karar"] = "devam"
        s = k.saat("kesin", t.tarih, kayit=False)
        k.slot("user", "kullanici_cevap", f"Kullanıcı yalnız saati söylüyor: «{s.metin}». İfadeyi aynen kullan.")
        k.dogrulama["cevap_kok"] = s.kokler
        args = {"text": buyuk_bas(metin), "time": iso(t.tarih, s.saat)}
        k.cagri(("reminder_create", args))
        k.sonuc("reminder_create", _ok({"reminder": {"reminder_id": _id(k.rng, "rm"), **args}}))
        k.slot("assistant", "son_mesaj", "Hatırlatıcının kurulduğunu zamanıyla kısaca bildir.")


def kur_sema_eksik_yapilacak(k: Kurucu, devam: bool):
    k.hucre["ask_when_unsure"] = True
    k.hucre["belirsizlik"] = "sema_eksik"
    k.dogrulama["soru_hedefi"] = "baslik"
    k.ilgili("todo_add")
    k.karar_alanlari["eksik"] = ["title"]
    k.yonerge["kullanici"] = ("Kullanıcı yapılacaklar listesine bir şey eklemek istediğini söylüyor ama NE "
                              f"ekleneceğini söylemiyor. Çerçeve: {k.rng.choice(LISTE_CERCEVE)}.")
    k.slot("assistant", "asistan_soru", "Listeye neyin ekleneceğini sor. İşlem yapılmış gibi konuşma.")
    if devam:
        k.hucre["karar"] = "devam"
        baslik = k.sec(KONULAR[k.konu]["yapilacak"])
        k.slot("user", "kullanici_cevap", f"Kullanıcı yalnız maddeyi söylüyor: «{baslik}».")
        k.dogrulama["cevap_kok"] = [baslik.split()[0][:4]]
        args = {"title": buyuk_bas(baslik)}
        k.cagri(("todo_add", args))
        k.sonuc("todo_add", _ok({"todo": {"todo_id": _id(k.rng, "td"), "done": False, **args}}))
        k.slot("assistant", "son_mesaj", "Maddenin eklendiğini kısaca bildir.")


def _referans(k: Kurucu, alan: str):
    """İki adaylı okuma adımı; (liste aracı, args, adaylar, silme/güncelleme aracı, kimlik alanı, istek) döndürür."""
    rng = k.rng
    k.hucre["belirsizlik"] = "referans"
    if alan == "takvim":
        ad = k.sec(ADLAR)
        t = k.tarih(["bugun_yarin", "haftanin_gunu", "mutlak"])
        isler = k.sec_n(TAKVIM_ISLERI, 2)
        saatler = [rng.randint(*(saat_ipucu(i) or (9, 18))) for i in isler]
        if saatler[0] == saatler[1]:
            raise Gecersiz("aynı saat")
        if t.tarih == k.simdi.date() and saatler[0] <= k.simdi.hour + 1:
            raise Gecersiz("bugün geçmiş toplantı")
        adaylar = [{"event_id": _id(rng, "ev"), "title": f"{ad} ile {i}", "start": iso(t.tarih, time(h, 0))}
                   for i, h in zip(isler, saatler)]
        k.dogrulama["kok"] += t.kokler + [ad]
        istek = f"«{t.metin}» {ad} ile olan toplantıyı/buluşmayı iptal etmek istiyor (hangisi olduğunu belirtmiyor)"
        return ("calendar_list_events", {"date_from": t.tarih.isoformat(), "query": ad}, "events", adaylar,
                "calendar_delete_event", "event_id", istek)
    if alan == "yapilacak":
        sorgu, grup = k.sec(YAPILACAK_GRUPLARI)
        adaylar = [{"todo_id": _id(rng, "td"), "title": b, "done": False} for b in rng.sample(grup, 2)]
        k.dogrulama["kok"].append(sorgu[:4])
        istek = f"«{sorgu}» ile ilgili maddeyi tamamlandı olarak işaretlemek istiyor (hangisi olduğunu belirtmiyor)"
        return ("todo_list", {"filter": "open", "query": sorgu}, "todos", adaylar, "todo_update", "todo_id", istek)
    sorgu, grup = k.sec(HATIRLATICI_GRUPLARI)
    adaylar = []
    for b in grup:
        gun = k.simdi.date() + timedelta(days=rng.randint(1, 5))
        adaylar.append({"reminder_id": _id(rng, "rm"), "text": b,
                        "time": iso(gun, time(rng.randint(*(saat_ipucu(b) or (8, 21))), 0))})
    k.dogrulama["kok"].append(sorgu[:4])
    istek = f"«{sorgu}» ile ilgili hatırlatıcıyı silmek istiyor (hangisi olduğunu belirtmiyor)"
    return ("reminder_list", {"query": sorgu}, "reminders", adaylar, "reminder_delete", "reminder_id", istek)


def kur_referans(k: Kurucu, devam: bool):
    k.hucre["ask_when_unsure"] = True
    alan = k.rng.choice(["takvim", "yapilacak", "hatirlatici"])
    k.hucre["alan"] = alan
    k.hucre["islem"] = "guncelle" if alan == "yapilacak" else "sil"
    liste, largs, anahtar, adaylar, islem_araci, kimlik, istek = _referans(k, alan)
    k.karar_alanlari.update({"hedef": alan, "aday_sayisi": 2})
    k.dogrulama["soru_hedefi"] = "aday"
    baslik_alani = "title" if alan != "hatirlatici" else "text"
    k.dogrulama["adaylar"] = [a[baslik_alani] for a in adaylar]
    k.yonerge["kullanici"] = f"Kullanıcı {istek}. Kısa ve doğal yaz."
    k.cagri((liste, largs))
    k.sonuc(liste, _ok({anahtar: adaylar}))
    k.slot("assistant", "asistan_soru", "Araç sonucundaki İKİ adayı (ayırt edici bilgileriyle, ör. başlık/saat) "
                                        "sayıp hangisini kastettiğini sor. İşlem yapılmış gibi konuşma.")
    if devam:
        k.hucre["karar"] = "devam"
        secilen = k.rng.choice(adaylar)
        k.slot("user", "kullanici_cevap", f"Kullanıcı «{secilen[baslik_alani]}» olanı seçiyor; kısa cevap "
                                          "(ör. başlığın bir parçası ya da saati).")
        args = {kimlik: secilen[kimlik]} | ({"done": True} if islem_araci == "todo_update" else {})
        k.cagri((islem_araci, args))
        sonuc = _ok({"todo": {**secilen, "done": True}}) if islem_araci == "todo_update" else \
            _ok({"deleted_id": secilen[kimlik]})
        k.sonuc(islem_araci, sonuc)
        k.slot("assistant", "son_mesaj", "İşlemin yapıldığını, seçilen kaydın adıyla kısaca bildir.")


def kur_varsay_bildir(k: Kurucu):
    k.hucre["ask_when_unsure"] = False
    if k.rng.random() < 0.5:
        t, s, args, _ = k_takvim_ekle(k, varsay=True)
        args["start"] = iso(t.tarih, s.varsayilan)
        hhmm = f"{s.varsayilan:%H:%M}"
        k.karar_alanlari["varsayim"] = {"start.saat": hhmm, "gerekce": f"«{s.metin}» için varsayılan"}
        k.dogrulama["varsayim_saat"] = hhmm
        k.dogrulama["izinli_saat"].append(hhmm)
        _takvim_kaydet(k, args, f"Etkinliği eklediğini söyle ve saati {hhmm} olarak VARSAYDIĞINI açıkça belirt "
                                f"(kullanıcı yalnız «{s.metin}» demişti); istenirse değiştirilebileceğini ekle.")
        return
    metin = k.sec(KONULAR[k.konu]["hatirlatici"])
    k.hucre["alan"] = k.karar_alanlari["hedef"] = "hatirlatici"
    t = k.tarih()
    k.hucre["belirsizlik"] = "sema_eksik"
    k.dogrulama["kok"] += t.kokler
    k.dogrulama["kavram"].append(metin)
    k.dogrulama["saat_yasak"] = k.dogrulama["dilim_yasak"] = True
    if t.tarih == k.simdi.date() and k.simdi.hour >= 9:
        raise Gecersiz("bugün 09:00 geçti")
    k.karar_alanlari["eksik"] = ["time.saat"]
    k.karar_alanlari["varsayim"] = {"time.saat": "09:00", "gerekce": "saat verilmemiş hatırlatıcı"}
    k.dogrulama["varsayim_saat"] = "09:00"
    k.dogrulama["izinli_saat"].append("09:00")
    k.yonerge["kullanici"] = (f"Kullanıcı «{metin}» için «{t.metin}» hatırlatıcı istiyor ama SAAT SÖYLEMİYOR "
                              "(dilim de yok). Zaman ifadesini aynen kullan.")
    args = {"text": buyuk_bas(metin), "time": iso(t.tarih, time(9, 0))}
    k.cagri(("reminder_create", args))
    k.sonuc("reminder_create", _ok({"reminder": {"reminder_id": _id(k.rng, "rm"), **args}}))
    k.slot("assistant", "son_mesaj", "Hatırlatıcıyı kurduğunu söyle ve saati 09:00 olarak VARSAYDIĞINI açıkça "
                                     "belirt; istenirse değiştirilebileceğini ekle.")


# ---------------------------------------------------------------- bulamadim / kapsam_disi / sohbet

def kur_bulamadim(k: Kurucu):
    rng = k.rng
    k.dogrulama["olumsuz"] = True
    tur = rng.choice(["hafiza", "kisi", "takvim_sil", "yapilacak"])
    k.hucre["islem"] = "oku"
    if tur == "hafiza":
        k.hucre["alan"] = "hafiza"
        istek = k.sec(HAFIZA_BOS)
        k.yonerge["kullanici"] = f"Kullanıcı geçmiş kayıtlarından «{istek}» bilgisini arıyor."
        k.cagri(("memory_search", {"query": istek}))
        k.sonuc("memory_search", _ok({"results": []}))
    elif tur == "kisi":
        k.hucre["alan"] = "kisi"
        ad = k.sec(ADLAR)
        k.dogrulama["kok"].append(ad)
        k.yonerge["kullanici"] = f"Kullanıcı rehberinde «{ad}» adlı birinin kayıtlı olup olmadığını / numarasını soruyor."
        k.cagri(("contacts_search", {"query": ad}))
        k.sonuc("contacts_search", _ok({"contacts": []}))
    elif tur == "takvim_sil":
        k.hucre.update({"alan": "takvim", "islem": "sil"})
        baslik = k.sec(KONULAR[k.konu]["etkinlik"])
        t = k.tarih(["bugun_yarin", "haftanin_gunu", "mutlak"])
        k.dogrulama["kok"] += t.kokler
        k.dogrulama["kavram"].append(baslik)
        k.yonerge["kullanici"] = f"Kullanıcı «{t.metin}» olan «{baslik}» etkinliğini iptal etmek istiyor."
        k.cagri(("calendar_list_events", {"date_from": t.tarih.isoformat(), "query": baslik.split()[0]}))
        k.sonuc("calendar_list_events", _ok({"events": []}))
    else:
        k.hucre["alan"] = "yapilacak"
        sorgu, _ = k.sec(YAPILACAK_GRUPLARI)
        k.dogrulama["kok"].append(sorgu[:4])
        k.yonerge["kullanici"] = f"Kullanıcı listesinde «{sorgu}» ile ilgili açık bir madde olup olmadığını soruyor."
        k.cagri(("todo_list", {"filter": "open", "query": sorgu}))
        k.sonuc("todo_list", _ok({"todos": []}))
    k.slot("assistant", "son_mesaj", "Araç sonucu BOŞ: aranan şeyin bulunamadığını kısaca söyle. Hiçbir bilgi uydurma, "
                                     "işlem yapılmış gibi konuşma. Öneri yapacaksan yalnız sunulan araçlarla yapılabilecek bir şey öner.")


def kur_kapsam_disi(k: Kurucu):
    k.hucre.update({"alan": "-", "islem": "-"})
    istek = k.sec(KAPSAM_DISI)
    k.dogrulama["olumsuz"] = True
    k.yonerge["kullanici"] = f"Kullanıcı asistandan şunu istiyor: {istek}. Somut bir istek yaz (kişi/konu uydurabilirsin)."
    k.slot("assistant", "son_mesaj", "Sunulan araçlarla bunu YAPAMADIĞINI kısaca ve nazikçe söyle; yapmış gibi "
                                     "konuşma. Başka bir şey önerme.")


def kur_sohbet(k: Kurucu):
    k.hucre.update({"alan": "-", "islem": "-"})
    k.yonerge["kullanici"] = f"Kullanıcı mesajı: {k.sec(SOHBET)}."
    k.slot("assistant", "son_mesaj", "Araç çağırmadan kısa, doğal bir cevap ver. Bilgi uydurma; güncel bilgi gerekiyorsa "
                                     "bilemeyeceğini söyle.")


# ---------------------------------------------------------------- değerlendirme: görülmemiş araçlar (E3, specs/02 §7)
# Yalnız bolum="degerlendirme" tohumlarında. Değerler kasıtlı olarak elle ve küçük: amaç dil çeşitliliği değil,
# modelin hiç görmediği bir şemayı okuyup kullanması. Kip: cagir | sor | yok (araç sunulmaz → yapamam).
HELDOUT_PAY = 0.35
HELDOUT_SENARYO = {
    "note_create": [
        {"args": {"title": "Kitap önerileri", "content": "Simyacı ve Kürk Mantolu Madonna"}, "kok": ["kitap", "simyac"],
         "istek": "«kitap önerileri» başlıklı bir not almak istiyor; içeriği: «Simyacı ve Kürk Mantolu Madonna»",
         "eksik": ("content", "icerik", "notun başlığını («kitap önerileri») söylüyor ama içeriğini SÖYLEMİYOR")},
        {"args": {"title": "Wi-Fi bilgisi", "content": "Misafir ağı ev_misafir"}, "kok": ["wi", "misafir"],
         "istek": "«Wi-Fi bilgisi» başlıklı not almak istiyor; içeriği: «misafir ağı ev_misafir»",
         "eksik": ("content", "icerik", "«Wi-Fi bilgisi» diye not almak istiyor ama ne yazılacağını SÖYLEMİYOR")}],
    "timer_set": [
        {"args": {"duration_min": 25, "label": "Pomodoro"}, "kok": ["25", "pomodoro"],
         "istek": "«25 dakikalık» bir «pomodoro» zamanlayıcısı istiyor",
         "eksik": ("duration_min", "sure", "pomodoro için zamanlayıcı istiyor ama SÜRE SÖYLEMİYOR")},
        {"args": {"duration_min": 90}, "kok": ["bir buçuk saat"],
         "istek": "«bir buçuk saat» sonra çalacak bir zamanlayıcı istiyor",
         "eksik": ("duration_min", "sure", "zamanlayıcı kurulmasını istiyor ama SÜRE SÖYLEMİYOR")}],
    "expense_add": [
        {"args": {"amount": 250, "category": "food", "description": "Market alışverişi"}, "kok": ["250", "market"],
         "istek": "bugünkü «250 lira» «market alışverişi» harcamasını kaydetmek istiyor",
         "eksik": ("amount", "tutar", "market alışverişi harcamasını kaydetmek istiyor ama TUTAR SÖYLEMİYOR")},
        {"args": {"amount": 45, "category": "transport", "description": "Taksi"}, "kok": ["45", "taksi"],
         "istek": "«45 lira» «taksi» harcamasını kaydetmek istiyor",
         "eksik": ("amount", "tutar", "taksi harcamasını kaydetmek istiyor ama TUTAR SÖYLEMİYOR")}],
    "shopping_list_add": [
        {"args": {"items": ["süt", "yumurta", "ekmek"]}, "kok": ["süt", "yumurta", "ekmek"],
         "istek": "alışveriş listesine «süt», «yumurta» ve «ekmek» eklemek istiyor",
         "eksik": ("items", "baslik", "alışveriş listesine bir şeyler eklemek istiyor ama NE olduğunu SÖYLEMİYOR")}],
    "habit_log": [
        {"args": {"habit": "Kitap okuma", "amount": 20}, "kok": ["kitap", "20"],
         "istek": "bugün «20 sayfa» «kitap okuma» alışkanlığını tamamladığını kaydetmek istiyor",
         "eksik": ("habit", "baslik", "bugünkü alışkanlığını yaptığını kaydetmek istiyor ama HANGİ alışkanlık olduğunu SÖYLEMİYOR")}],
    "note_search": [
        {"args": {"query": "doktor"}, "kok": ["doktor"], "istek": "notlarında «doktor» ile ilgili ne yazdığını arıyor",
         "sonuc": {"notes": [{"note_id": "nt_311", "title": "Doktor kontrolü",
                              "snippet": "Kan tahlili sonuçlarını bir sonraki randevuya götür."}]}}],
}


def kur_heldout(k: Kurucu):
    from harness.tools import HELDOUT  # noqa: F401 — şemalar generate.ornekler içinde sema() ile alınır
    rng = k.rng
    arac = rng.choice(list(HELDOUT_SENARYO))
    sen = rng.choice(HELDOUT_SENARYO[arac])
    kip = rng.choice(["cagir", "cagir", "sor", "yok"] if "eksik" in sen else ["cagir", "cagir", "yok"])
    k.hucre.update({"alan": f"heldout:{arac}", "islem": "yaz", "heldout": True,
                    "karar": {"cagir": "cagir", "sor": "sor", "yok": "kapsam_disi"}[kip]})
    k.karar_alanlari.update({"hedef": arac, "karar": k.hucre["karar"]})
    if kip == "yok":  # araç sunulmaz: aynı istek → yapamam
        k.dogrulama["olumsuz"] = True
        k.dogrulama["kok"] += sen["kok"]
        k.yonerge["kullanici"] = f"Kullanıcı {sen['istek']}. İfadeleri aynen kullan."
        k.slot("assistant", "son_mesaj", "Sunulan araçlarla bunu YAPAMADIĞINI kısaca söyle; yapmış gibi konuşma, "
                                         "sunulmayan bir araçla alternatif önerme.")
        return
    if kip == "sor":
        alan, hedef, aciklama = sen["eksik"]
        k.hucre.update({"belirsizlik": "sema_eksik", "ask_when_unsure": True})
        k.ilgili(arac)
        k.karar_alanlari["eksik"] = [alan]
        k.dogrulama["soru_hedefi"] = hedef
        k.yonerge["kullanici"] = f"Kullanıcı {aciklama}."
        k.slot("assistant", "asistan_soru", "Eksik zorunlu bilgiyi sor; değer önerme, işlem yapılmış gibi konuşma.")
        return
    k.dogrulama["kok"] += sen["kok"]
    k.yonerge["kullanici"] = f"Kullanıcı {sen['istek']}. İfadeleri aynen kullan, başka bilgi ekleme."
    k.cagri((arac, sen["args"]))
    kimlik = {"note_id": f"nt_{rng.randint(100, 999)}"} if arac == "note_create" else {}
    k.sonuc(arac, _ok(sen.get("sonuc") or {arac.split("_")[0]: kimlik | sen["args"]}))
    k.slot("assistant", "son_mesaj", "İşin yapıldığını (ya da arama sonucunu) araç sonucuna dayanarak kısaca bildir.")


# ---------------------------------------------------------------- v1'de eksik kalan araçlar (29.10 kapsam boşluğu)
# file_search, calendar_update_event, calendar_find_free_time, todo_delete, alarm_delete hiç çağrılmıyordu;
# ayrıca hiçbir araç sonucu hata değildi. Silmelerde harness onayının reddi (K2: user_declined) burada girer.
RED_PAYI = 0.3

DOSYALAR = [  # (kullanıcının söyleyişi, query, file_type, dosya adı)
    ("bütçe tablosu", "bütçe", "spreadsheet", "Butce_2026.xlsx"),
    ("tez taslağı", "tez taslak", "document", "Tez_Taslak_v3.docx"),
    ("kira sözleşmesi", "kira sözleşmesi", "pdf", "Kira_Sozlesmesi.pdf"),
    ("proje sunumu", "proje sunum", "presentation", "Proje_Sunumu.pptx"),
    ("özgeçmiş", "özgeçmiş", "document", "Ozgecmis_2026.docx"),
    ("fatura", "fatura", "pdf", "Elektrik_Faturasi_Eylul.pdf"),
    ("tatil fotoğrafları", "tatil", "image", "Tatil_Fethiye_012.jpg"),
    ("staj raporu", "staj raporu", "document", "Staj_Raporu_Son.docx"),
    ("ders notları", "ders notları", "pdf", "Veri_Yapilari_Notlar.pdf"),
    ("harcama tablosu", "harcama", "spreadsheet", "Aylik_Harcamalar.xlsx"),
    ("vize evrakları", "vize", "pdf", "Vize_Basvuru_Formu.pdf"),
    ("python ödevi", "ödev", "code", "odev3_cozum.py"),
]
DOSYA_TUR_TR = {"spreadsheet": "Excel tablosu", "document": "Word belgesi", "pdf": "PDF", "presentation": "sunum",
                "image": "fotoğraf", "code": "kod dosyası"}
SURELER = [(30, "yarım saat"), (60, "bir saat"), (60, "1 saat"), (90, "bir buçuk saat"), (120, "iki saat"),
           (45, "45 dakika")]
DILIM_ENUM = [("morning", "sabah", (8, 12)), ("afternoon", "öğleden sonra", (13, 18)), ("evening", "akşam", (18, 22)),
              ("any", None, (9, 20))]


def _red(k: Kurucu, ad: str, kimlik: str):
    """Silme sonucu: çoğunlukla başarılı, RED_PAYI oranında harness onayı reddedilmiş (K2)."""
    if k.rng.random() < RED_PAYI:
        k.dogrulama["olumsuz"] = True
        k.karar_alanlari["onay"] = "reddedildi"
        k.sonuc(ad, {"ok": False, "error": {"code": "user_declined", "message": "Kullanıcı onay vermedi."}})
        return "Araç sonucu: kullanıcı onay penceresinde işlemi REDDETTİ. Silinmediğini kısaca söyle; tekrar deneme, " \
               "yapılmış gibi konuşma."
    k.sonuc(ad, _ok({"deleted_id": kimlik}))
    return "Silindiğini, kaydın adıyla kısaca bildir."


def kur_dosya(k: Kurucu, bos=False):
    rng = k.rng
    k.hucre.update({"alan": "dosya", "islem": "oku", "cihaz": "pc"})
    soyleyis, sorgu, tur, ad = k.sec(DOSYALAR)
    args = {"query": sorgu}
    tur_metni = ""
    if rng.random() < 0.4:
        args["file_type"] = tur
        tur_metni = f" Dosya türünü de söylüyor: «{DOSYA_TUR_TR[tur]}»."
        k.dogrulama["kok"].append(DOSYA_TUR_TR[tur].split()[0][:4])
    k.dogrulama["kavram"].append(soyleyis)
    k.yonerge["kullanici"] = f"Kullanıcı bilgisayarındaki «{soyleyis}» dosyasını arıyor / nerede olduğunu soruyor.{tur_metni}"
    k.cagri(("file_search", args))
    if bos:
        k.dogrulama["olumsuz"] = True
        k.sonuc("file_search", _ok({"files": []}))
        k.slot("assistant", "son_mesaj", "Araç sonucu BOŞ: dosyanın bulunamadığını kısaca söyle. Dosya adı/yol uydurma.")
        return
    gun = (k.simdi.date() - timedelta(days=rng.randint(2, 90))).isoformat()
    klasor = rng.choice(["Belgeler", "Masaüstü", "İndirilenler", "Belgeler/Okul", "Belgeler/İş"])
    k.sonuc("file_search", _ok({"files": [{"path": f"C:/Users/kullanici/{klasor}/{ad}", "name": ad,
                                           "modified": gun, "file_type": tur}]}))
    k.slot("assistant", "son_mesaj", "Bulunan dosyanın adını ve klasörünü araç sonucuna dayanarak kısaca söyle; "
                                     "sonuçta olmayan dosya ekleme.")


def _tek_etkinlik(k: Kurucu, t):
    baslik = buyuk_bas(k.sec(KONULAR[k.konu]["etkinlik"]))
    lo, hi = SAAT_ARALIGI[k.konu]
    saat_ = k.rng.randint(lo, max(lo, hi - 1))
    if t.tarih == k.simdi.date() and saat_ <= k.simdi.hour + 1:
        raise Gecersiz("bugün geçmiş etkinlik")
    return {"event_id": _id(k.rng, "ev"), "title": baslik, "start": iso(t.tarih, time(saat_, 0))}


def kur_takvim_guncelle(k: Kurucu, eksik=False, devam=False):
    """calendar_list_events → tek aday → calendar_update_event (yeni saat). eksik: yeni saat söylenmemiş → sor."""
    k.hucre.update({"alan": "takvim", "islem": "guncelle"})
    t = k.tarih(["bugun_yarin", "haftanin_gunu", "mutlak"])
    ev = _tek_etkinlik(k, t)
    k.dogrulama["kok"] += t.kokler
    k.dogrulama["kavram"].append(ev["title"])
    k.cagri(("calendar_list_events", {"date_from": t.tarih.isoformat(), "query": ev["title"].split()[0].replace("İ", "i").replace("I", "ı").lower()}))
    k.sonuc("calendar_list_events", _ok({"events": [ev]}))
    k.ilgili("calendar_update_event")
    eski = int(ev["start"][11:13])
    if eksik:
        k.hucre["ask_when_unsure"] = True
        k.hucre["belirsizlik"] = "sema_eksik"
        k.karar_alanlari["eksik"] = ["start.saat"]
        k.dogrulama["saat_yasak"] = k.dogrulama["dilim_yasak"] = True
        k.dogrulama["soru_hedefi"] = "saat"
        k.yonerge["kullanici"] = (f"Kullanıcı «{t.metin}» olan «{ev['title'].lower()}» etkinliğinin saatini değiştirmek / "
                                  "ertelemek istiyor ama YENİ SAATİ SÖYLEMİYOR. Zaman ifadesini aynen kullan.")
        k.slot("assistant", "asistan_soru", "Etkinliği bulduğunu kısaca belirtip yeni saatin kaç olacağını sor. "
                                            "Saat önerme, işlem yapılmış gibi konuşma.")
        if not devam:
            return
        k.hucre["karar"] = "devam"
    for _ in range(20):
        s = k.saat("kesin", t.tarih, kayit=not eksik)
        if s.saat.hour != eski:
            break
    else:
        raise Gecersiz("aynı saat")
    yeni = {"event_id": ev["event_id"], "start": iso(t.tarih, s.saat)}
    if eksik:
        k.slot("user", "kullanici_cevap", f"Kullanıcı yalnız yeni saati söylüyor: «{s.metin}». İfadeyi aynen kullan.")
        k.dogrulama["cevap_kok"] = s.kokler
    else:
        k.dogrulama["kok"] += s.kokler
        k.yonerge["kullanici"] = (f"Kullanıcı «{t.metin}» olan «{ev['title'].lower()}» etkinliğini «{s.metin}» saatine "
                                  "almak istiyor. Zaman ifadelerini aynen kullan.")
    k.cagri(("calendar_update_event", yeni))
    k.sonuc("calendar_update_event", _ok({"event": {**ev, **yeni}}))
    k.slot("assistant", "son_mesaj", "Etkinliğin yeni saate alındığını araç sonucundaki tarih ve saatle kısaca bildir.")


def kur_bos_zaman(k: Kurucu):
    rng = k.rng
    k.hucre.update({"alan": "takvim", "islem": "oku"})
    t = k.tarih(["bugun_yarin", "haftanin_gunu", "haftaya_gun", "mutlak"])
    sure, sure_metni = rng.choice(SURELER)
    enum, dilim, (lo, hi) = rng.choice(DILIM_ENUM)
    if t.tarih == k.simdi.date():
        lo = max(lo, k.simdi.hour + 1)
    if hi - lo < 2:
        raise Gecersiz("dilim geçti")
    args = {"date": t.tarih.isoformat(), "duration_min": sure} | ({"between": enum} if dilim else {})
    k.dogrulama["kok"] += t.kokler + [sure_metni.split()[0]] + ([dilim.split()[0][:5]] if dilim else [])
    k.yonerge["kullanici"] = (f"Kullanıcı «{t.metin}»" + (f" «{dilim}»" if dilim else "") +
                              f" «{sure_metni}» boş vakti olup olmadığını / ne zaman boş olduğunu soruyor. "
                              "İfadeleri aynen kullan.")
    k.cagri(("calendar_find_free_time", args))
    son = hi - -(-sure // 60)  # aralık dilimin içinde bitsin
    baslangic = sorted(rng.sample(range(lo, son + 1), k=min(rng.randint(0, 2), son + 1 - lo))) if son >= lo else []
    if not baslangic:
        k.dogrulama["olumsuz"] = True
        k.sonuc("calendar_find_free_time", _ok({"slots": []}))
        k.slot("assistant", "son_mesaj", "Araç sonucu BOŞ: o aralıkta istenen süre kadar boş vakit olmadığını kısaca "
                                         "söyle. Saat uydurma.")
        return
    slots = []
    for h in baslangic:
        bas = datetime.combine(t.tarih, time(h, 0))
        bit = bas + timedelta(minutes=sure * rng.choice([1, 1, 2]))
        if bit.date() != t.tarih or bit.hour > hi:
            bit = bas + timedelta(minutes=sure)
        slots.append({"start": iso(t.tarih, bas.time()), "end": iso(t.tarih, bit.time())})
    if len(slots) == 2 and slots[1]["start"] < slots[0]["end"]:
        slots = slots[:1]
    k.sonuc("calendar_find_free_time", _ok({"slots": slots}))
    k.slot("assistant", "son_mesaj", "Araç sonucundaki boş aralıkları saatleriyle kısaca söyle; sonuçta olmayan saat "
                                     "ekleme, etkinlik eklemeyi kendiliğinden yapmış gibi konuşma.")


def kur_yapilacak_sil(k: Kurucu):
    k.hucre.update({"alan": "yapilacak", "islem": "sil"})
    sorgu, grup = k.sec(YAPILACAK_GRUPLARI)
    madde = {"todo_id": _id(k.rng, "td"), "title": k.rng.choice(grup), "done": False}
    k.dogrulama["kok"].append(sorgu[:4])
    k.yonerge["kullanici"] = (f"Kullanıcı listesindeki «{sorgu}» ile ilgili maddeyi listeden tamamen silmek / "
                              "kaldırmak istiyor (tamamlandı değil, silinsin).")
    k.cagri(("todo_list", {"filter": "open", "query": sorgu}))
    k.sonuc("todo_list", _ok({"todos": [madde]}))
    k.cagri(("todo_delete", {"todo_id": madde["todo_id"]}))
    k.slot("assistant", "son_mesaj", _red(k, "todo_delete", madde["todo_id"]))


def kur_alarm_sil(k: Kurucu):
    """İki tur: alarm kurulur, kullanıcı sonra vazgeçer → önceki sonuçtaki kimlikle alarm_delete."""
    rng = k.rng
    k.hucre.update({"alan": "alarm", "islem": "sil"})
    s = saat_ornekle("kesin", rng)
    args = {"time": f"{s.saat:%H:%M}"}
    k.hucre["saat_ifadesi"] = "kesin"
    k.dogrulama["izinli_saat"].append(args["time"])
    k.dogrulama["kok"] += s.kokler
    k.yonerge["kullanici"] = f"Kullanıcı alarm kurulmasını istiyor; saat: «{s.metin}». İfadeyi aynen kullan."
    alarm_id = _id(rng, "al")
    k.cagri(("alarm_set", args))
    k.sonuc("alarm_set", _ok({"alarm": {"alarm_id": alarm_id, **args}}))
    k.slot("assistant", "ara_mesaj", "Alarmın kurulduğunu saatiyle kısaca bildir.")
    k.slot("user", "kullanici_cevap", "Kullanıcı vazgeçiyor ve az önce kurulan alarmı silmesini/iptal etmesini istiyor; "
                                      "saati tekrar söylemeden kısa yazsın (ör. «vazgeçtim, onu sil»).")
    k.cagri(("alarm_delete", {"alarm_id": alarm_id}))
    k.slot("assistant", "son_mesaj", _red(k, "alarm_delete", alarm_id))


# ---------------------------------------------------------------- kurucular: hata sonuçları (specs/02 hata tablosu)

def _hata(kod: str, mesaj: str, **ek) -> dict:
    return {"ok": False, "error": {"code": kod, "message": mesaj, **ek}}


ERISILEMEDI_KURUCULARI = [(kur_cagir_takvim, "takvim"), (kur_cagir_hatirlatici, "hatirlatici"),
                          (kur_cagir_yapilacak, "yapilacak"), (kur_cagir_alarm, "alarm")]


def kur_erisilemedi(k: Kurucu):
    """unavailable: yazma aracı geçici hata verir → yapılamadığını söyler, yapılmış gibi konuşmaz."""
    kurucu, alan = k.rng.choice(ERISILEMEDI_KURUCULARI)
    k.hucre.update({"alan": alan, "islem": "yaz"})
    k.karar_alanlari["hedef"] = alan
    kurucu(k)
    i = max(i for i, a in enumerate(k.iskelet) if a["rol"] == "tool")
    k.iskelet[i]["sonuc"] = _hata("unavailable", "Hizmete şu an ulaşılamıyor.")
    k.hucre["hata"] = "unavailable"
    k.dogrulama["olumsuz"] = True
    k.yonerge["son_mesaj"] = ("Araç sonucu HATA (unavailable): işlem YAPILAMADI, hizmete şu an ulaşılamıyor. "
                              "Yapılamadığını kısaca söyle, biraz sonra tekrar denenebileceğini ekleyebilirsin; "
                              "yapılmış gibi konuşma.")


def kur_cakisma(k: Kurucu, devam: bool = False):
    """conflict: aynı saatte başka etkinlik var → eklenmediğini ve çakışmayı söyler, ne yapılacağını sorar.
    devam: kullanıcı yeni saat verir → yeni saatle eklenir."""
    k.hucre.update({"alan": "takvim", "islem": "yaz"})
    k.karar_alanlari["hedef"] = "takvim"
    t, s, args, _ = k_takvim_ekle(k)
    args["start"] = iso(t.tarih, s.saat)
    for _ in range(20):
        diger = buyuk_bas(k.sec(KONULAR[k.konu]["etkinlik"]))
        if diger.lower() != args["title"].lower():
            break
    else:
        raise Gecersiz("çakışan başlık")
    k.cagri(("calendar_create_event", args))
    k.sonuc("calendar_create_event", _hata("conflict", "Bu saatte başka bir etkinlik var.", conflicting_event={
        "event_id": _id(k.rng, "ev"), "title": diger, "start": args["start"]}))
    k.hucre["hata"] = "conflict"
    yonerge = (f"Araç sonucu HATA (conflict): etkinlik EKLENMEDİ, aynı saatte «{diger}» var. Eklenmediğini ve "
               "çakışmayı kısaca söyle, başka bir saate mi alınsın diye sor. Eklenmiş gibi konuşma, saat önerme.")
    if not devam:
        k.dogrulama["olumsuz"] = True
        k.slot("assistant", "son_mesaj", yonerge)
        return
    k.slot("assistant", "ara_mesaj", yonerge)
    for _ in range(20):
        s2 = k.saat("kesin", t.tarih, kayit=False)
        if s2.saat.hour != s.saat.hour:
            break
    else:
        raise Gecersiz("aynı saat")
    k.slot("user", "kullanici_cevap", f"Kullanıcı başka saate alınmasını istiyor; yalnız yeni saati söylüyor: "
                                      f"«{s2.metin}». İfadeyi aynen kullan.")
    k.dogrulama["cevap_kok"] = s2.kokler
    k.dogrulama["izinli_saat"].append(f"{s2.saat:%H:%M}")
    _takvim_kaydet(k, {**args, "start": iso(t.tarih, s2.saat)})


def kur_bulunamadi(k: Kurucu):
    """not_found: listede görünen kayıt silinirken bulunamaz (başka cihazdan silinmiş) → silinemediğini söyler."""
    rng = k.rng
    if rng.random() < 0.5:
        k.hucre.update({"alan": "yapilacak", "islem": "sil"})
        sorgu, grup = k.sec(YAPILACAK_GRUPLARI)
        madde = {"todo_id": _id(rng, "td"), "title": rng.choice(grup), "done": False}
        k.dogrulama["kok"].append(sorgu[:4])
        k.yonerge["kullanici"] = (f"Kullanıcı listesindeki «{sorgu}» ile ilgili maddeyi listeden tamamen silmek / "
                                  "kaldırmak istiyor (tamamlandı değil, silinsin).")
        k.cagri(("todo_list", {"filter": "open", "query": sorgu}))
        k.sonuc("todo_list", _ok({"todos": [madde]}))
        ad, kimlik = "todo_delete", {"todo_id": madde["todo_id"]}
        yeniden = ("todo_list", {"filter": "open", "query": sorgu}, {"todos": []})
    else:
        k.hucre.update({"alan": "takvim", "islem": "sil"})
        t = k.tarih(["bugun_yarin", "haftanin_gunu", "mutlak"])
        ev = _tek_etkinlik(k, t)
        k.dogrulama["kok"] += t.kokler
        k.dogrulama["kavram"].append(ev["title"])
        k.yonerge["kullanici"] = (f"Kullanıcı «{t.metin}» olan «{ev['title'].lower()}» etkinliğini takviminden "
                                  "silmek / iptal etmek istiyor. Zaman ifadesini aynen kullan.")
        sorgu = ev["title"].split()[0].replace("İ", "i").replace("I", "ı").lower()
        k.cagri(("calendar_list_events", {"date_from": t.tarih.isoformat(), "query": sorgu}))
        k.sonuc("calendar_list_events", _ok({"events": [ev]}))
        ad, kimlik = "calendar_delete_event", {"event_id": ev["event_id"]}
        yeniden = ("calendar_list_events", {"date_from": t.tarih.isoformat(), "query": sorgu}, {"events": []})
    k.karar_alanlari["hedef"] = k.hucre["alan"]
    k.cagri((ad, kimlik))
    k.sonuc(ad, _hata("not_found", "Kayıt bulunamadı."))
    # Liste az önce kaydı göstermişti: tahmin yürütmek yerine yeniden bakar, kanıta dayanarak konuşur
    k.cagri(yeniden[:2])
    k.sonuc(yeniden[0], _ok(yeniden[2]))
    k.hucre["hata"] = "not_found"
    k.dogrulama["olumsuz"] = True
    k.slot("assistant", "son_mesaj", "Araç sonuçları: silme sırasında kayıt BULUNAMADI (not_found), yeniden bakınca "
                                     "listede de artık YOK. Silme işlemini sen yapmadın; kaydın artık listede "
                                     "görünmediğini kısaca söyle. Sildim deme, neden olduğunu uydurma, kimlik yazma.")


KURUCULAR = {
    "cagir": [("takvim", "yaz", kur_cagir_takvim), ("hatirlatici", "yaz", kur_cagir_hatirlatici),
              ("yapilacak", "yaz", kur_cagir_yapilacak), ("alarm", "yaz", kur_cagir_alarm),
              ("takvim", "oku", kur_cagir_takvim_oku), ("yapilacak", "oku", kur_cagir_yapilacak_oku),
              ("hafiza", "oku", kur_cagir_hafiza)],
    "cagir_coklu": [("takvim", "yaz", kur_cagir_coklu)],
    "sor": [("takvim", "yaz", lambda k: kur_sema_eksik_takvim(k, False)),
            ("hatirlatici", "yaz", lambda k: kur_sema_eksik_hatirlatici(k, False)),
            ("yapilacak", "yaz", lambda k: kur_sema_eksik_yapilacak(k, False)),
            ("-", "-", lambda k: kur_referans(k, False)), ("-", "-", lambda k: kur_referans(k, False))],
    "devam": [("takvim", "yaz", lambda k: kur_sema_eksik_takvim(k, True)),
              ("hatirlatici", "yaz", lambda k: kur_sema_eksik_hatirlatici(k, True)),
              ("yapilacak", "yaz", lambda k: kur_sema_eksik_yapilacak(k, True)),
              ("-", "-", lambda k: kur_referans(k, True)), ("-", "-", lambda k: kur_referans(k, True))],
    "varsay_bildir": [("takvim", "yaz", kur_varsay_bildir)],
    "bulamadim": [("-", "oku", kur_bulamadim)],
    "kapsam_disi": [("-", "-", kur_kapsam_disi)],
    "sohbet": [("-", "-", kur_sohbet)],
}


# Hedefli dalga (kume="v1_bosluk"): yalnız v1'de eksik kalan araçlar. Karar ağırlıkları aynı mantık.
BOSLUK_KURUCULAR = {
    "cagir": [("dosya", "oku", kur_dosya), ("takvim", "guncelle", kur_takvim_guncelle),
              ("takvim", "oku", kur_bos_zaman), ("yapilacak", "sil", kur_yapilacak_sil),
              ("alarm", "sil", kur_alarm_sil)],
    "sor": [("takvim", "guncelle", lambda k: kur_takvim_guncelle(k, eksik=True))],
    "devam": [("takvim", "guncelle", lambda k: kur_takvim_guncelle(k, eksik=True, devam=True))],
    "bulamadim": [("dosya", "oku", lambda k: kur_dosya(k, bos=True))],
}
BOSLUK_AGIRLIK = {"cagir": 70, "sor": 10, "devam": 10, "bulamadim": 10}
# Hata dalgası (kume="v2_hata"): v2'de hiç olmayan conflict / unavailable sonuçları.
# İlk karar hep doğru çağrıdır; öğretilen davranış hatadan sonraki mesajda (hucre["hata"]).
# kur_bulunamadi (not_found) dalgada yok: kimlikler hep önceki sonuçtan geldiği için yalnız yarış durumunda
# oluşur ve doğru cevap belirsiz; iki denemede yargıç 34 örnekten 31'ini reddetti, gerekçeler çelişkili (29.10).
HATA_KURUCULAR = {"cagir": [("-", "-", kur_erisilemedi), ("-", "-", kur_cakisma),
                            ("-", "-", lambda k: kur_cakisma(k, devam=True))]}
KUMELER = {"tam": (KURUCULAR, KARAR_AGIRLIK), "v1_bosluk": (BOSLUK_KURUCULAR, BOSLUK_AGIRLIK),
           "v2_hata": (HATA_KURUCULAR, {"cagir": 100})}
# Şema çeşitliliği dalgası (kume="v3_cesit"): harness/cesit.py — hazır setin binlerce aracında sor/çağır/yok
from harness.cesit import CESIT_AGIRLIK, CESIT_KURUCULAR  # noqa: E402
KUMELER["v3_cesit"] = (CESIT_KURUCULAR, CESIT_AGIRLIK)
# Hata düzeltme dalgası (kume="v4_duzelt"): harness/duzelt.py — yanlış çağrı → şema hatası → düzeltilmiş çağrı
from harness.duzelt import DUZELT_AGIRLIK, DUZELT_KURUCULAR  # noqa: E402
KUMELER["v4_duzelt"] = (DUZELT_KURUCULAR, DUZELT_AGIRLIK)
# C5 hedefli dalgalar (harness/c5_tohum.py): niyet/hedef 4'lüleri, araçsız genel/hesap, kalabalık liste
from harness.c5_tohum import (  # noqa: E402
    C5_GENEL_AGIRLIK, C5_GENEL_KURUCULAR,
    C5_HEDEF_AGIRLIK, C5_HEDEF_KURUCULAR,
    C5_KALABALIK_AGIRLIK, C5_KALABALIK_KURUCULAR,
    C5_NIYET_AGIRLIK, C5_NIYET_KURUCULAR,
)
KUMELER["c5_niyet"] = (C5_NIYET_KURUCULAR, C5_NIYET_AGIRLIK)
KUMELER["c5_genel"] = (C5_GENEL_KURUCULAR, C5_GENEL_AGIRLIK)
KUMELER["c5_kalabalik"] = (C5_KALABALIK_KURUCULAR, C5_KALABALIK_AGIRLIK)
KUMELER["c5_hedef"] = (C5_HEDEF_KURUCULAR, C5_HEDEF_AGIRLIK)


def tohum(rng: random.Random, seed_id: str, karar: str | None = None, bolum: str = "egitim",
          kume: str = "tam") -> dict:
    kurucular, agirlik = KUMELER[kume]
    if bolum == "degerlendirme" and karar is None and kume == "tam" and rng.random() < HELDOUT_PAY:
        k = Kurucu(rng, "cagir", "-", "-", bolum)
        kur_heldout(k)
        return k.bitir(seed_id) | {"bolum": bolum}
    karar = karar or rng.choices(list(agirlik), weights=list(agirlik.values()))[0]
    for _ in range(50):
        alan, islem, kurucu = rng.choice(kurucular[karar])
        k = Kurucu(rng, karar, alan, islem, bolum)
        try:
            kurucu(k)
        except Gecersiz:
            continue
        if karar == "sor":
            k.karar_alanlari["karar"] = "sor"
        elif karar == "devam":
            k.karar_alanlari["karar"] = "sor"  # ilk karar soru; devamı iskelette
        return k.bitir(seed_id) | {"bolum": bolum}
    raise RuntimeError(f"{karar} için geçerli tohum kurulamadı")


def tohumlar(n: int, run: str, rng_seed: int = 0, bolum: str = "egitim", kume: str = "tam") -> list[dict]:
    rng = random.Random(rng_seed)
    return [tohum(rng, f"{run}-{i:05d}", bolum=bolum, kume=kume) for i in range(n)]


_birlestir()
