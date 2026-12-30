"""Doğrulayıcı kuralları; vakaların çoğu p0 turunda görülen gerçek öğretmen hatalarından."""
import random

from harness.seeds import tohum
from harness.validate import katla, kesin_saat_var, kontrol


def _devam_hatirlatici():
    """Sabit tohum (rastgele üretime bağlı olmasın): 10 Eylül 2027 Cuma, saat eksik → kullanıcı "gece on" der."""
    zaman = "2027-09-10T22:00:00+03:00"
    return {
        "seed_id": "fx", "simdi": "2027-08-30T16:17:00+03:00", "araclar": ["reminder_create", "todo_list"],
        "hucre": {"karar": "devam", "alan": "hatirlatici", "belirsizlik": "sema_eksik", "ask_when_unsure": True},
        "stil": {"ton": "kisa_eksik", "yazim": "duzgun", "hitap": "siz"},
        "iskelet": [{"rol": "user", "slot": "kullanici"}, {"rol": "assistant", "slot": "asistan_soru"},
                    {"rol": "user", "slot": "kullanici_cevap"},
                    {"rol": "assistant", "cagrilar": [{"name": "reminder_create",
                                                       "arguments": {"text": "Ödevi sisteme yükle", "time": zaman}}]},
                    {"rol": "tool", "name": "reminder_create", "sonuc": {"ok": True, "data": {"reminder": {"time": zaman}}}},
                    {"rol": "assistant", "slot": "son_mesaj"}],
        "dogrulama": {"kok": ["10", "eyl"], "kavram": ["ödevi sisteme yükle"], "saat_yasak": True, "dilim_yasak": True,
                      "yasak_ifade": [], "cevap_kok": ["gece", "on"], "soru_hedefi": "saat", "adaylar": [],
                      "izinli_saat": ["22:00"], "izinli_tarih": ["2027-09-10"], "varsayim_saat": None, "olumsuz": False},
    }


IYI = {"kullanici": ["10 eylül ödevi sisteme yükle diye hatırlat", "ödevi sisteme yükle, 10 eylül hatırlatır mısın",
                     "10 eylül için ödevi sisteme yükle hatırlatıcısı"],
       "asistan_soru": "10 Eylül için kuruyorum. Saat kaçta hatırlatayım?", "kullanici_cevap": "gece onda",
       "son_mesaj": "Tamam, 10 Eylül Cuma 22:00 için hatırlatıcıyı kurdum."}


def test_temiz_cikti_gecer():
    k = kontrol(_devam_hatirlatici(), IYI)
    assert k == {"genel": [], "varyant": [[], [], []]}


def test_yanlis_gun_adi_yakalanir():
    k = kontrol(_devam_hatirlatici(), IYI | {"son_mesaj": "10 Eylül Perşembe 22:00 için kurdum."})
    assert "yanlis_gun_adi" in k["genel"]


def test_uydurma_saat_ve_tarih():
    k = kontrol(_devam_hatirlatici(), IYI | {"son_mesaj": "11 Eylül 21:30 için hatırlatıcıyı kurdum."})
    assert {"uydurma_saat", "uydurma_tarih"} <= set(k["genel"])


def test_eksik_saat_sizinti_ve_tirnak():
    c = IYI | {"kullanici": ["10 eylülde saat 9da ödevi sisteme yükle hatırlat",
                             "«10 eylül» ödevi sisteme yükle hatırlat", IYI["kullanici"][2]]}
    k = kontrol(_devam_hatirlatici(), c)
    assert "eksik_saat_sizdi" in k["varyant"][0]
    assert "tirnak_kopyasi" in k["varyant"][1]
    assert k["varyant"][2] == []


def test_karaktersiz_asistan_ve_soru():
    c = IYI | {"asistan_soru": "Saat kacta hatirlatmami istersin?"}
    assert "turkce_karaktersiz_asistan" in kontrol(_devam_hatirlatici(), c)["genel"]
    c = IYI | {"asistan_soru": "Hatırlatıcıyı kurdum, başka bir şey var mı?"}
    k = kontrol(_devam_hatirlatici(), c)["genel"]
    assert "soruda_yapildi_iddiasi" in k and "soru_hedefi_yok:saat" in k


def test_hafiza_tarihi_uydurma_sayilmaz():
    t = tohum(random.Random(0), "x", "cagir")
    while t["iskelet"][1]["cagrilar"][0]["name"] != "memory_search":
        t = tohum(random.Random(random.randrange(10**6)), "x", "cagir")
    d = t["iskelet"][2]["sonuc"]["data"]["results"][0]["date"]
    from datetime import date
    from harness.timeexpr import AYLAR
    g = date.fromisoformat(d)
    c = {"kullanici": ["bunu hatırlıyor musun"] * 3, "son_mesaj": f"{g.day} {AYLAR[g.month - 1]} tarihli kayıtta geçiyor."}
    assert "uydurma_tarih" not in kontrol(t, c)["genel"]


def test_katla_ve_saat_tespiti():
    assert katla("Çarşamba İĞNE") == "carsamba igne"
    for s in ("saat 9da", "14:30'da", "akşam yedi buçukta", "3'te gel"):
        assert kesin_saat_var(s), s
    for s in ("yarın", "3 gün sonra", "17 mart", "haftaya salı"):
        assert not kesin_saat_var(s), s


def test_kisa_dogru_soru_karaktersiz_sayilmaz_ama_ascii_turkce_yakalanir():
    t = _devam_hatirlatici()
    assert "turkce_karaktersiz_asistan" not in kontrol(t, IYI | {"asistan_soru": "Tabii, saat kaçta olsun?"})["genel"]
    assert "turkce_karaktersiz_asistan" not in kontrol(t, IYI | {"asistan_soru": "Tabii, ne zaman istersiniz?"})["genel"]
    assert "turkce_karaktersiz_asistan" in kontrol(t, IYI | {"asistan_soru": "Saat kacta hatirlatayim?"})["genel"]


def test_olumsuzluk_cekimleri():
    from harness.validate import OLUMSUZ
    for s in ("rastlayamadım", "sipariş veremiyorum", "bunu yapamam", "kayıt bulunamadı", "böyle bir aracım yok"):
        assert OLUMSUZ.search(katla(s)), s


def test_hitap_karisikligi():
    t = _devam_hatirlatici()
    assert "hitap_karisik" in kontrol(t, IYI | {"son_mesaj": "10 Eylül Cuma 22:00 için kurdum. İstersen değiştiririm, siz bilirsiniz."})["genel"]
    for f in ("Hatırlatıcınızı 10 Eylül Cuma 22:00'ye kurdum, isterseniz değiştirebilirim.",
              "Hatırlatıcını 10 Eylül Cuma 22:00'ye kurdum, istersen değiştirebilirim.",
              "10 Eylül Cuma 22:00 için kesin olarak kurdum."):
        assert "hitap_karisik" not in kontrol(t, IYI | {"son_mesaj": f})["genel"], f
    assert "hitap_karisik" not in kontrol(t, IYI | {"son_mesaj": "Deniz'le görüşmeni 10 Eylül Cuma 22:00'ye kurdum, istersen değiştiririm."})["genel"]


def test_dogru_yazilan_ozel_karaktersiz_sozcukler():
    t = _devam_hatirlatici()
    for q in ("Hangi saatte hatırlatayım, istersen sabah da olur?", "Saat kaçta olsun, istersen söyle?"):
        assert "turkce_karaktersiz_asistan" not in kontrol(t, IYI | {"asistan_soru": q})["genel"], q


def test_soru_isaretsiz_rica_gecerli():
    t = _devam_hatirlatici()
    assert "soru_isareti_yok" not in kontrol(t, IYI | {"asistan_soru": "Hangi saatte olacağını söylerseniz hemen kurayım."})["genel"]
    assert "soru_isareti_yok" in kontrol(t, IYI | {"asistan_soru": "Saat bilgisi eksik."})["genel"]


def test_sunulmayan_arac_onerisi():
    t = _devam_hatirlatici() | {"araclar": ["todo_list", "memory_search"]}
    k = kontrol(t, IYI | {"son_mesaj": "Bunu yapamam. İsterseniz bir hatırlatıcı kurabilirim."})
    assert "sunulmayan_arac_onerisi" in k["genel"]
    assert "sunulmayan_arac_onerisi" in kontrol(t, IYI | {"son_mesaj": "Yapamam ama notlarınızı kaydedebilirim."})["genel"]
    t2 = t | {"araclar": ["reminder_create"]}
    assert "sunulmayan_arac_onerisi" not in kontrol(t2, IYI | {"son_mesaj": "Yapamam. İsterseniz hatırlatıcı kurabilirim."})["genel"]


def test_saat_ipucu():
    from harness.seeds import saat_ipucu
    assert saat_ipucu("Akşam ilacını iç") == (18, 21) and saat_ipucu("aile kahvaltısı") == (7, 10)
    assert saat_ipucu("proje toplantısı") is None
