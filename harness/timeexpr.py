"""Zaman ifadesi örnekleyici: hedef tarih/saat + Türkçe ifadesi birlikte üretilir (specs/00, specs/01).

Model tarihi hesaplamaz; kod "şimdi"ye göre bir hedef seçer, ifadeyi ve çözülmüş değeri
birlikte döndürür. Doğrulayıcı argümandaki değeri buradaki değerle karşılaştırır,
cümlede ifadenin geçtiğini `kokler` üzerinden kontrol eder.
"""
import random
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

TR_TZ = timezone(timedelta(hours=3))  # Türkiye 2016'dan beri sabit UTC+3

GUNLER = ["pazartesi", "salı", "çarşamba", "perşembe", "cuma", "cumartesi", "pazar"]
AYLAR = ["ocak", "şubat", "mart", "nisan", "mayıs", "haziran", "temmuz", "ağustos",
         "eylül", "ekim", "kasım", "aralık"]
SAYILAR = ["sıfır", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz", "on",
           "on bir", "on iki"]

TARIH_TURLERI = ["bugun_yarin", "goreli_gun", "haftanin_gunu", "haftaya_gun", "mutlak"]
SAAT_TURLERI = ["kesin", "dilim"]

# Dilim → varsay_bildir hücrelerinde kullanılan varsayılan saat (specs/01 varsayım tablosu)
DILIMLER = {
    "sabah": time(9, 0),
    "öğlen": time(12, 0),
    "öğleden sonra": time(15, 0),
    "akşamüstü": time(17, 0),
    "akşam": time(19, 0),
    "gece": time(22, 0),
}


class BelirsizIfade(ValueError):
    """Bu "şimdi" için istenen tür belirsiz bir ifade üretir; tohum üretici başka tür seçer."""


@dataclass
class TarihIfadesi:
    tur: str
    metin: str
    tarih: date
    kokler: list[str] = field(default_factory=list)


@dataclass
class SaatIfadesi:
    tur: str
    metin: str
    saat: time | None          # dilimde None: kesin saat söylenmemiştir
    varsayilan: time | None    # dilimde varsay_bildir için
    kokler: list[str] = field(default_factory=list)


def rastgele_simdi(rng: random.Random) -> datetime:
    """E9: "şimdi" çapası 2026-01-01..2027-12-31, 07:00..23:30."""
    gun = date(2026, 1, 1) + timedelta(days=rng.randrange(730))
    dakika = rng.randrange(7 * 60, 23 * 60 + 31)
    return datetime.combine(gun, time(dakika // 60, dakika % 60), TR_TZ)


def tarih_ornekle(tur: str, simdi: datetime, rng: random.Random) -> TarihIfadesi:
    bugun = simdi.date()
    if tur == "bugun_yarin":
        n, metin = rng.choice([(0, "bugün"), (1, "yarın"), (2, "öbür gün"), (2, "yarından sonra")])
        return TarihIfadesi(tur, metin, bugun + timedelta(days=n), metin.split()[:1])
    if tur == "goreli_gun":
        n = rng.randint(3, 10)
        sayi = rng.choice([str(n), SAYILAR[n]])
        return TarihIfadesi(tur, f"{sayi} gün sonra", bugun + timedelta(days=n), [sayi, "gün"])
    if tur == "haftanin_gunu":
        # Bugünden sonraki ilk X (bugünün kendisi hariç, 1..6 gün). "bu X" yalnız aynı hafta içindeyse.
        n = rng.randint(1, 6)
        hedef = bugun + timedelta(days=n)
        gun = GUNLER[hedef.weekday()]
        ayni_hafta = hedef.isocalendar()[:2] == bugun.isocalendar()[:2]
        metin = f"bu {gun}" if ayni_hafta and rng.random() < 0.5 else gun
        return TarihIfadesi(tur, metin, hedef, [gun[:4]])
    if tur == "haftaya_gun":
        # Bir sonraki takvim haftasının (pazartesi başlangıçlı) X günü. Hafta sonu söylenen
        # "haftaya pazartesi" insanlar arasında da iki türlü anlaşılıyor; pilotta üretilmez.
        if bugun.weekday() >= 5:
            raise BelirsizIfade("hafta sonu 'haftaya X' belirsiz")
        gun_idx = rng.randrange(7)
        pazartesi = bugun - timedelta(days=bugun.weekday()) + timedelta(days=7)
        hedef = pazartesi + timedelta(days=gun_idx)
        gun = GUNLER[gun_idx]
        return TarihIfadesi(tur, f"haftaya {gun}", hedef, ["haftaya", gun[:4]])
    if tur == "mutlak":
        hedef = bugun + timedelta(days=rng.randint(3, 75))
        ay = AYLAR[hedef.month - 1]
        metin = rng.choice([f"{hedef.day} {ay}", f"{hedef.day} {ay} {GUNLER[hedef.weekday()]}"])
        return TarihIfadesi(tur, metin, hedef, [str(hedef.day), ay[:3]])
    raise ValueError(f"bilinmeyen tarih türü: {tur}")


def _saat_kelime(saat: time) -> tuple[str, str]:
    """15:30 → ("öğleden sonra", "üç buçuk"). Dilim, 12 saatlik okumayı belirsizlikten kurtarır."""
    h, m = saat.hour, saat.minute
    if 5 <= h < 12:
        dilim = "sabah"
    elif h == 12:
        dilim = "öğlen"
    elif 13 <= h < 17:
        dilim = "öğleden sonra"
    elif 17 <= h < 22:
        dilim = "akşam"
    else:
        dilim = "gece"
    h12 = h % 12 or 12
    kelime = SAYILAR[h12] + (" buçuk" if m == 30 else "")
    return dilim, kelime


def saat_ornekle(tur: str, rng: random.Random, aralik: tuple[int, int] = (7, 22)) -> SaatIfadesi:
    if tur == "kesin":
        saat = time(rng.randint(*aralik), rng.choice([0, 0, 0, 15, 30, 30, 45]))
        biçim = rng.choice(["rakam", "rakam_saat", "kelime"]) if saat.minute in (0, 30) else rng.choice(["rakam", "rakam_saat"])
        if biçim == "rakam":
            metin = f"{saat:%H:%M}"
            kok = [f"{saat.hour}"]
        elif biçim == "rakam_saat":
            metin = f"saat {saat.hour}" + (f".{saat.minute:02d}" if saat.minute else "")
            kok = ["saat", f"{saat.hour}"]
            if saat.hour <= 12:  # "saat 8" 08:00 mı 20:00 mı belirsiz → dilimle sabitle
                dilim, _ = _saat_kelime(saat)
                metin = f"{dilim} {metin}"
                kok.insert(0, dilim.split()[0][:4])
        else:
            dilim, kelime = _saat_kelime(saat)
            metin = f"{dilim} {kelime}"
            kok = [dilim.split()[0][:4], kelime.split()[0][:3]]
        return SaatIfadesi(tur, metin, saat, None, kok)
    if tur == "dilim":
        metin = rng.choice(list(DILIMLER))
        return SaatIfadesi(tur, metin, None, DILIMLER[metin], [metin.split()[0][:4]])
    raise ValueError(f"bilinmeyen saat türü: {tur}")


def iso(tarih: date, saat: time) -> str:
    return datetime.combine(tarih, saat, TR_TZ).isoformat()
