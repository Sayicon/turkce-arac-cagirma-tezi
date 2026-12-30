import random
from datetime import date, datetime, time

import pytest

from harness.timeexpr import (GUNLER, BelirsizIfade, SAAT_TURLERI, TARIH_TURLERI, TR_TZ, iso, rastgele_simdi,
                              saat_ornekle, tarih_ornekle)

# 2026-10-27 Salı
SALI = datetime(2026, 10, 27, 14, 0, tzinfo=TR_TZ)


def test_haftaya_gun_bir_sonraki_takvim_haftasi():
    for seed in range(50):
        t = tarih_ornekle("haftaya_gun", SALI, random.Random(seed))
        assert date(2026, 11, 2) <= t.tarih <= date(2026, 11, 8)  # sonraki pazartesi..pazar
        assert t.metin == f"haftaya {GUNLER[t.tarih.weekday()]}"


def test_haftaya_hafta_sonu_uretilmez():
    cumartesi = datetime(2026, 10, 31, 10, 0, tzinfo=TR_TZ)
    with pytest.raises(BelirsizIfade):
        tarih_ornekle("haftaya_gun", cumartesi, random.Random(0))


def test_rakam_saat_ogleden_once_dilimsiz_degil():
    for seed in range(300):
        s = saat_ornekle("kesin", random.Random(seed))
        if s.metin.split()[0] == "saat":  # dilimsiz "saat N" yalnız 13+ olabilir
            assert s.saat.hour >= 13, s.metin


def test_haftanin_gunu_bugunden_sonra_ve_gun_adi_dogru():
    for seed in range(50):
        t = tarih_ornekle("haftanin_gunu", SALI, random.Random(seed))
        assert 1 <= (t.tarih - SALI.date()).days <= 6
        assert t.metin.split()[-1] == GUNLER[t.tarih.weekday()]
        if t.metin.startswith("bu "):
            assert t.tarih.isocalendar()[:2] == SALI.date().isocalendar()[:2]


def test_bugun_yarin():
    beklenen = {"bugün": 0, "yarın": 1, "öbür gün": 2, "yarından sonra": 2}
    for seed in range(20):
        t = tarih_ornekle("bugun_yarin", SALI, random.Random(seed))
        assert (t.tarih - SALI.date()).days == beklenen[t.metin]


def test_mutlak_gelecekte_ve_gun_adi_tutarli():
    for seed in range(50):
        t = tarih_ornekle("mutlak", SALI, random.Random(seed))
        assert t.tarih > SALI.date()
        parca = t.metin.split()
        assert int(parca[0]) == t.tarih.day
        if len(parca) == 3:
            assert parca[2] == GUNLER[t.tarih.weekday()]


@pytest.mark.parametrize("tur", TARIH_TURLERI)
def test_kokler_metinde_geciyor(tur):
    for seed in range(30):
        simdi = rastgele_simdi(random.Random(seed))
        if tur == "haftaya_gun" and simdi.weekday() >= 5:
            continue
        t = tarih_ornekle(tur, simdi, random.Random(seed))
        assert all(k in t.metin for k in t.kokler), (t.metin, t.kokler)


def test_kesin_saat_kelime_bicimi_belirsiz_degil():
    for seed in range(200):
        s = saat_ornekle("kesin", random.Random(seed))
        assert s.saat is not None
        if " buçuk" in s.metin or s.metin.split()[0] in ("sabah", "öğlen", "öğleden", "akşam", "gece"):
            assert s.metin.split()[0] in ("sabah", "öğlen", "öğleden", "akşam", "gece")


@pytest.mark.parametrize("tur", SAAT_TURLERI)
def test_saat_kokleri(tur):
    for seed in range(50):
        s = saat_ornekle(tur, random.Random(seed))
        assert all(k in s.metin for k in s.kokler), (s.metin, s.kokler)


def test_dilim_saat_vermez_varsayilan_verir():
    s = saat_ornekle("dilim", random.Random(1))
    assert s.saat is None and s.varsayilan is not None


def test_simdi_araligi_ve_iso():
    for seed in range(100):
        n = rastgele_simdi(random.Random(seed))
        assert date(2026, 1, 1) <= n.date() <= date(2027, 12, 31)
        assert time(7, 0) <= n.time() <= time(23, 30)
    assert iso(date(2026, 3, 17), time(16, 30)) == "2026-03-17T16:30:00+03:00"
