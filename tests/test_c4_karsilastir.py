import json

import pytest

from scripts.c4_karsilastir import esle, gun_farki, oku, sonuc
from scripts.massive_kisa_liste import kisalt


def test_kisa_liste_yalniz_araclari_degistirir():
    araclar = [{"function": {"name": f"a{i}"}} for i in range(12)]
    o = {"ornek_id": "test-evet", "seed_id": "test", "araclar": araclar,
         "massive_gt": {"a7": {}}, "ask": True}
    kisa = kisalt(o)
    assert len(kisa["araclar"]) == 5 and araclar[7] in kisa["araclar"]
    assert kisa["araclar"] == kisalt(o | {"ornek_id": "test-hayir", "ask": False})["araclar"]
    assert kisa | {"araclar": araclar} == o
    assert len(o["araclar"]) == 12
    with pytest.raises(ValueError):
        kisalt(o | {"massive_gt": {"olmayan": {}}})


def test_gun_farki_saat_degisimini_ve_eksik_ofseti_dislar():
    a = "2026-12-27T08:15:00+03:00"
    assert gun_farki(a, "2026-12-28T08:15:00+03:00")
    assert not gun_farki(a, "2026-12-28T08:15:00")
    assert not gun_farki(a, "2026-12-28T08:16:00+03:00")
    assert not gun_farki(a, "08:15")


def test_eslesme_sira_bagimsiz_ve_eksik_karar_yasak():
    a = {"seed_id": "s", "altin": "sor", "tahmin": "cagir"}
    b = dict(a, tahmin="sor")
    eski = {("ornek", 1): a, ("ornek", 3): b}
    yeni = {("ornek", 3): b, ("ornek", 1): b}
    cift = esle(eski, yeni, (1, 2, 1))
    assert cift == [(a, b), (b, b)]
    assert sonuc(cift, lambda p: p["tahmin"] == "sor") == "1/2 (%50,0) | 2/2 (%100,0) | +50,0 | - | 0 | 1"
    with pytest.raises(ValueError, match="anahtar"):
        esle(eski, {}, (1, 2, 1))
    with pytest.raises(ValueError, match="etiketi"):
        esle(eski, yeni | {("ornek", 1): dict(b, altin="metin")}, (1, 2, 1))


def test_karisik_surumu_ve_cift_karari_reddet(tmp_path):
    yol = tmp_path / "gunluk.jsonl"
    p = dict(ornek_id="a", j=1, seed_id="s", olcum_surumu=3, tahmin="sor")
    for kayitlar in [[p, p], [dict(p, olcum_surumu=2)], [dict(p, hata="timeout")]]:
        yol.write_text("\n".join(map(json.dumps, kayitlar)), encoding="utf8")
        with pytest.raises(ValueError):
            oku(yol)
