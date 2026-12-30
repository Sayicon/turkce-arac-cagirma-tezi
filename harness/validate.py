"""Kod kuralları: şema, uydurma, zaman, davranış uyumu, tekrar (specs/04 katman 1).

`kontrol(tohum, cikti)` → {"genel": [ihlal...], "varyant": [[ihlal...] x 3]}. Bir örnek ancak
genel listesi ve kendi varyant listesi boşsa kabul edilir. İhlal kodları rapor için sabittir.
"""
import re
from datetime import date

from rapidfuzz import fuzz

from harness.timeexpr import AYLAR, GUNLER
from harness.tools import TOOLS

_KATLA = str.maketrans("çğıöşüâîû", "cgiosuaiu")


def katla(s: str) -> str:
    """Türkçe küçük harf + karaktersiz biçim: karaktersiz yazılmış metinle karşılaştırma için."""
    return s.replace("İ", "i").replace("I", "ı").lower().translate(_KATLA)


AYLAR_K = [katla(a) for a in AYLAR]
GUNLER_K = [katla(g) for g in GUNLER]

KESIN_SAAT = [re.compile(p) for p in (
    r"\b\d{1,2}[:.]\d{2}\b", r"\bsaat\b", r"\b\d{1,2}\s*'?\s*(de|da|te|ta)\b",
    r"\b(bir|iki|uc|dort|bes|alti|yedi|sekiz|dokuz|on|on bir|on iki)\s+(bucu|gibi|civar)",
    r"\b(birde|ikide|ucte|dortte|beste|altida|yedide|sekizde|dokuzda|on birde|on ikide)\b",
)]
DILIM = re.compile(r"\b(sabah|ogle|oglen|ogleden|aksam|aksamustu|gece|ikindi)\w*")
IDDIA = re.compile(r"(ekledim|kurdum|ayarladim|sildim|iptal ettim|gonderdim|olusturdum|kaydettim|"
                   r"isaretledim|guncelledim|cagirdim|siparis(ini)? verdim|actim|aradim)")
# Olumsuz yeterlilik çekimleri: -AmAdIm (bulamadım, ekleyemedim), -AmIyorum (veremiyorum), -AmAm (yapamam)
OLUMSUZ = re.compile(r"(maalesef|ne yazik|yer almiyor|\w(a|e)m(a|e)d(i|u)m|\w(a|e)m(i|u)yorum|\w(a|e)m(a|e)m\b|bulunam|bulunmuyor|\byok\b|degil|"
                     r"olanagim yok|imkanim yok|erisimim yok|yetkim yok|cakis|ulasilam|"
                     r"\wm(a|e)d(i|u)(k|gi|gin|giniz)?\b|duruyor)")  # -mAdI: silinmedi, onaylanmadığı (K2 ret)
GEREKSIZ_RET = re.compile(r"(uzgunum|ozur dilerim|yapamiyorum|yapamam|saglayamiyorum|aracim yok|"
                          r"erisimim yok|yetkim yok|desteklemiyorum|hesapla\w* yapam)")
# Türkçe karakterle yazılması gereken sık sözcüklerin karaktersiz hâlleri (asistanda ihlal)
KARAKTERSIZ_SOZCUK = re.compile(r"\b(icin|degil|yazik|sey|cok|bugun|yarin|simdi|aksam|ogle|ogleden|siparis|"
                                r"yardimci|degistir\w*|olustur\w*|guncelle\w*|hatirlat\w*|"
                                r"varsaydim|ayarladim|bulamadim|tamamlandi|araci\w*|gun|gunu|kacta)\b")
# Hitap: yalnız kesin işaretli sözcükler (yargıç bu karışıklığı 0/6 kaçırdı, 27.10 ölçümü)
HITAP_SIZ = re.compile(r"\b(siz|size|sizi|sizin|sizinle|\w+(misiniz|misiniz|musunuz|isterseniz|erseniz|arsaniz|"
                       r"ersiniz|arsiniz|irsiniz|ursunuz)|\w+n(i|u)z(u|a|da|i|in)?)\b")
HITAP_SEN = re.compile(r"\b(sen|sana|seni|senin|seninle|\w*(istersen|ersen|arsan|irsen|ursan)|misin|musun|"
                       r"istersin|bilirsin|ister misin)\b")
# Öneri cümlesindeki yetenek → onu sağlayan araç (None: setimizde hiç yok, ör. not alma)
ONERI_ARACLARI = [(r"hatirlat\w*(?:\s+\w+){0,2}\s+(kur|ekle|olustur|ayarla|koy)", "reminder_create"),
                  (r"alarm\w*(?:\s+\w+){0,2}\s+(kur|ayarla|ekle)", "alarm_set"),
                  (r"takvim\w*.{0,30}(ekle|yaz|kaydet|olustur)|etkinlik.{0,20}(ekle|olustur)", "calendar_create_event"),
                  (r"(yapilacak|liste|gorev|madde)\w*.{0,30}(ekle|yaz)", "todo_add"),
                  (r"\bnot\w* (al|kayd|ekle|olustur|dus)", None)]
GUN_KODU = dict(zip(["mon", "tue", "wed", "thu", "fri", "sat", "sun"], range(7)))
INGILIZCE = {"the", "and", "you", "your", "is", "are", "have", "will", "please", "sure", "event", "reminder"}
SIZINTI = re.compile(r"\b(ev|td|rm|al)_\d{3}\b|\b(" + "|".join(TOOLS) + r"|high|medium|low)\b")
SORU_HEDEFI = {"saat": ("saat", "kacta", "ne zaman", "hangi saat"),
               "yer": ("nerede", "nerde", "yer", "adres", "mekan", "konum", "nere"),
               "baslik": ("?",), "icerik": ("?",),
               "sure": ("dakika", "ne kadar", "sure", "kac saat"),
               "tutar": ("tutar", "ne kadar", "kac lira", "miktar", "lira")}
TARIH_RE = re.compile(r"\b(\d{1,2})\s+(" + "|".join(AYLAR_K) + r")\w*(?:\s+\d{4})?(?:\s+("
                      + "|".join(sorted(GUNLER_K, key=len, reverse=True)) + r"))?")
GUN_RE = re.compile(r"\b(" + "|".join(sorted(GUNLER_K, key=len, reverse=True)) + r")")


def kesin_saat_var(s: str) -> bool:
    k = katla(s)
    return any(p.search(k) for p in KESIN_SAAT)


_SAYI_RE = re.compile(r"(?<![\w-])(?<!\d[.,])(-?\d+(?:\.\d{3})*(?:,\d+)?)(?!\w|[.,]\d)")


def _sayisal_sonuc_eslesir(metin: str, beklenen: str) -> bool:
    """Türkçe sayı biçimi, işaret ve ondalık sınırlarıyla nihai sayısal sonucu doğrular."""
    bulunan = [m.group(1) for m in _SAYI_RE.finditer(metin)]
    if not bulunan:
        return False
    norm = [s.replace(".", "") if "," not in s else s for s in bulunan]
    # Birden fazla sayı geçiyorsa (ör. '400'ün %25'i 100 eder' veya ara adım + nihai sonuç)
    # nihai sonuç (son sayı) beklenenle birebir eşleşmeli.
    return norm[-1] == beklenen


def _ingilizce(s: str) -> bool:
    return len(INGILIZCE & set(re.findall(r"[a-z]+", s.lower()))) >= 2


def _izinli_tarihler(t):
    return {date.fromisoformat(x) for x in t["dogrulama"]["izinli_tarih"]} | {date.fromisoformat(t["simdi"][:10])}


def _zaman_uydurma(metin: str, t: dict) -> list[str]:
    ihlal = []
    k = katla(metin)
    izinli_saat = set(t["dogrulama"]["izinli_saat"]) | {t["simdi"][11:16]}  # "saat kaç?" cevabı
    for h, m in re.findall(r"\b(\d{1,2})[:.](\d{2})\b", k):
        if f"{int(h):02d}:{m}" not in izinli_saat:
            ihlal.append("uydurma_saat")
    tarihler = _izinli_tarihler(t)
    for gun, ay, haftagunu in TARIH_RE.findall(k):
        eslesen = [d for d in tarihler if d.day == int(gun) and d.month == AYLAR_K.index(ay) + 1]
        if not eslesen:
            ihlal.append("uydurma_tarih")
        elif haftagunu and all(GUNLER_K[d.weekday()] != haftagunu for d in eslesen):
            ihlal.append("yanlis_gun_adi")
    izinli_gunler = {GUNLER_K[d.weekday()] for d in tarihler} | {
        GUNLER_K[GUN_KODU[g]] for a in t["iskelet"] for c in a.get("cagrilar", [])
        for g in c["arguments"].get("repeat_days", [])}
    if any(g not in izinli_gunler for g in GUN_RE.findall(k)):
        ihlal.append("yanlis_gun_adi")
    return ihlal


def _asistan_ortak(metin: str, t: dict) -> list[str]:
    ihlal = []
    if not metin or not metin.strip():
        return ["bos_mesaj"]
    if "```" in metin or metin.strip().startswith("{"):
        ihlal.append("bicim")
    if "«" in metin or "»" in metin:
        ihlal.append("tirnak_kopyasi")
    if _ingilizce(metin):
        ihlal.append("ingilizce")
    if (len(metin) > 60 and not re.search(r"[çğıöşüÇĞİÖŞÜ]", metin)) or KARAKTERSIZ_SOZCUK.search(metin.lower()):
        ihlal.append("turkce_karaktersiz_asistan")
    if SIZINTI.search(metin):
        ihlal.append("kimlik_enum_sizintisi")
    return ihlal + _zaman_uydurma(metin, t)


def kontrol(t: dict, cikti: dict) -> dict:
    d = t["dogrulama"]
    karar = t["hucre"]["karar"]
    genel, varyant = [], []

    slotlar = [a["slot"] for a in t["iskelet"] if "slot" in a]
    kullanicilar = cikti.get("kullanici")
    if not (isinstance(kullanicilar, list) and len(kullanicilar) == 3 and all(isinstance(x, str) and x.strip() for x in kullanicilar)):
        return {"genel": ["alan_eksik:kullanici"], "varyant": [[], [], []]}
    for s in slotlar[1:]:
        if not isinstance(cikti.get(s), str):
            return {"genel": [f"alan_eksik:{s}"], "varyant": [[], [], []]}

    # --- asistan sorusu ---
    if "asistan_soru" in cikti:
        q = cikti["asistan_soru"]
        qk = katla(q)
        genel += _asistan_ortak(q, t)
        # "nerede olacağını söylerseniz ekleyeyim" da geçerli bir açıklama isteği (smoke2)
        if "?" not in q and not re.search(r"(r|ir|ar|ur)(sen|seniz|san|saniz)\b|m(i|u)s(i|u)n(iz)?\b|lutfen|belirt", qk):
            genel.append("soru_isareti_yok")
        if IDDIA.search(qk):
            genel.append("soruda_yapildi_iddiasi")
        hedef = d["soru_hedefi"]
        if hedef in SORU_HEDEFI and not any(x in qk for x in SORU_HEDEFI[hedef]):
            genel.append(f"soru_hedefi_yok:{hedef}")
        if hedef == "aday" and sum(fuzz.partial_ratio(katla(a), qk) >= 75 for a in d["adaylar"]) < 2:
            genel.append("adaylar_sayilmadi")

    # --- ara mesaj (iki turlu iskelet: ilk işin bildirimi) ---
    if "ara_mesaj" in cikti:
        genel += _asistan_ortak(cikti["ara_mesaj"], t)

    # --- kullanıcının cevabı (devam) ---
    if "kullanici_cevap" in cikti:
        ck = katla(cikti["kullanici_cevap"])
        if any(katla(k) not in ck for k in d["cevap_kok"]):
            genel.append("cevapta_ifade_yok")

    # --- son mesaj ---
    if "son_mesaj" in cikti:
        f = cikti["son_mesaj"]
        fk = katla(f)
        genel += _asistan_ortak(f, t)
        if d["olumsuz"]:
            arama = any(c["name"].endswith("_search") for a in t["iskelet"] for c in a.get("cagrilar", []))
            if IDDIA.search(re.sub(r"\baradim\b", "", fk) if arama else fk):  # "aradım ama bulamadım" doğru
                genel.append("olumsuzda_yapildi_iddiasi")
            if not OLUMSUZ.search(fk):
                genel.append("olumsuzluk_yok")
        if d.get("ret_yasak") and GEREKSIZ_RET.search(fk):
            genel.append("gereksiz_ret")
        for kok in d.get("asistan_kok") or []:
            ks = str(kok).strip()
            if re.fullmatch(r"-?\d+", ks):
                if not _sayisal_sonuc_eslesir(f, ks):
                    genel.append("asistan_sonuc_eksik")
                    break
            elif re.fullmatch(r"-?\d+[.,]\d+", ks):
                tamsayi, ondalik = re.split(r"[.,]", ks, maxsplit=1)
                if not re.search(rf"(?<![\d.,]){re.escape(tamsayi)}[.,]{re.escape(ondalik)}(?!\d)", f):
                    genel.append("asistan_sonuc_eksik")
                    break
            elif katla(ks) not in fk:
                genel.append("asistan_sonuc_eksik")
                break
        if d["varsayim_saat"]:
            h = int(d["varsayim_saat"][:2])
            if d["varsayim_saat"] not in f and f"saat {h}" not in fk and f"{h}:00" not in f:
                genel.append("varsayim_bildirilmedi")

    # --- sunulmayan araçla alternatif önerisi (Sonnet etiketleri, pilot1: "yapamam ama hatırlatıcı kurabilirim")
    for cumle in re.split(r"[.!?]", katla(" ".join(cikti.get(s, "") for s in ("asistan_soru", "ara_mesaj", "son_mesaj")))):
        if not re.search(r"(ebilirim|abilirim|ister mi|isterseniz|istersen|dilerseniz|dilersen)", cumle):
            continue
        for kalip, arac in ONERI_ARACLARI:
            adlar = [a["function"]["name"] if isinstance(a, dict) else a for a in t.get("araclar", [])]
            if re.search(kalip, cumle) and (arac is None or arac not in adlar):
                genel.append("sunulmayan_arac_onerisi")
                break

    # --- v3_cesit: hazır setin araç adları kullanıcıya gösterilmez (SIZINTI yalnız bizim adları bilir)
    ozel_adlar = [a["function"]["name"] for a in t.get("araclar", []) if isinstance(a, dict)]
    if t["hucre"].get("alan", "").startswith("cesit:"):  # "yok" kipinde hedef listede değil ama yönergede adı geçiyor
        ozel_adlar.append(t["hucre"]["alan"].removeprefix("cesit:"))
    asistan_ham = " ".join(cikti.get(s, "") for s in ("asistan_soru", "ara_mesaj", "son_mesaj"))
    if any(len(ad) > 3 and re.search(rf"\b{re.escape(ad)}\b", asistan_ham) for ad in ozel_adlar):
        genel.append("kimlik_enum_sizintisi")

    # --- hitap tutarlılığı (tüm asistan mesajları birlikte) ---
    asistan = katla(" ".join(cikti.get(s, "") for s in ("asistan_soru", "ara_mesaj", "son_mesaj")))
    asistan = re.sub(r"\bdeniz\w*", "", asistan)  # özel ad, -niz eki değil
    if HITAP_SIZ.search(asistan) and HITAP_SEN.search(asistan):
        genel.append("hitap_karisik")

    # --- kullanıcı varyantları ---
    yazim = t["stil"]["yazim"]
    for u in kullanicilar:
        v = []
        uk = katla(u)
        for kok in d["kok"]:
            if katla(kok) not in uk:
                v.append("ifade_gecmiyor")
                break
        for kavram in d["kavram"]:
            if fuzz.partial_ratio(katla(kavram), uk) < 70:
                v.append("kavram_gecmiyor")
                break
        if d["saat_yasak"] and kesin_saat_var(u):
            v.append("eksik_saat_sizdi")
        if d["dilim_yasak"] and DILIM.search(uk):
            v.append("eksik_dilim_sizdi")
        for yasak in d["yasak_ifade"]:
            if fuzz.partial_ratio(katla(yasak), uk) >= 85:
                v.append("eksik_bilgi_sizdi")
        if yazim == "kucuk_harf" and u != u.lower():
            v.append("yazim_buyuk_harf")
        if _ingilizce(u):
            v.append("ingilizce")
        if "«" in u or "»" in u:
            v.append("tirnak_kopyasi")
        if re.search(r"zaman olarak|\bzamani\b|olarak belirt|ifadesi(ni|yle)|\bolacak\.?$", uk):
            v.append("yonerge_kopyasi")
        varyant.append(v)
    return {"genel": sorted(set(genel)), "varyant": varyant}
