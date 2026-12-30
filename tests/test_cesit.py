import collections
import json

import pytest
from jsonschema import Draft202012Validator

from harness import disa_aktar
from harness.generate import ogretmen_istemi, ornekler
from harness.seeds import tohumlar
from harness.validate import kontrol


@pytest.fixture(scope="module")
def ornek_tohumlar(arac_havuzu):
    return tohumlar(1000, "test_cesit", rng_seed=7, kume="v3_cesit")


def _adlar(t):
    return [a["function"]["name"] for a in t["araclar"]]


def test_karar_dagilimi_ve_liste_boyu(ornek_tohumlar):
    say = collections.Counter(t["hucre"]["karar"] for t in ornek_tohumlar)
    assert set(say) == {"cagir", "sor", "devam", "kapsam_disi"}
    assert say["sor"] > say["cagir"] > say["devam"]
    boy = [len(t["araclar"]) for t in ornek_tohumlar]
    assert min(boy) >= 3 and max(boy) <= 30 and sum(b >= 15 for b in boy) > 20


def test_cagri_semaya_uyar_ve_hedef_listede(ornek_tohumlar):
    for t in ornek_tohumlar:
        semalar = {a["function"]["name"]: a["function"]["parameters"] for a in t["araclar"]}
        for a in t["iskelet"]:
            for c in a.get("cagrilar", []):
                assert c["name"] in semalar
                assert not list(Draft202012Validator(semalar[c["name"]]).iter_errors(c["arguments"]))


def test_sorda_eksik_alan_cagrida_yok_ve_arac_sunulu(ornek_tohumlar):
    for t in ornek_tohumlar:
        if t["hucre"]["karar"] != "sor":
            continue
        assert t["karar_alanlari"]["hedef"] in _adlar(t)
        assert t["karar_alanlari"]["eksik"] and "asistan_soru" in t["yonerge"]
        assert "SÖYLEMİYOR" in t["yonerge"]["kullanici"]
        # söylenmeyecek değer "geçmeli" listesinde olamaz (31.10 duman testi: 22 ret bu çelişkiden)
        assert not set(t["dogrulama"]["kok"]) & set(t["dogrulama"]["yasak_ifade"])


def test_yokta_hedef_ve_benzeri_listede_yok(ornek_tohumlar):
    from harness.cesit import _parcalar
    for t in ornek_tohumlar:
        if t["hucre"]["karar"] != "kapsam_disi":
            continue
        hedef = t["hucre"]["alan"].removeprefix("cesit:")
        assert hedef not in _adlar(t)
        assert not any(_parcalar(a) & _parcalar(hedef) for a in _adlar(t))
        assert t["dogrulama"]["olumsuz"]


def test_uctan_uca_ornek_ve_disa_aktarim(ornek_tohumlar):
    t = next(x for x in ornek_tohumlar if x["hucre"]["karar"] == "devam")
    istem = ogretmen_istemi(t)[1]["content"]
    assert all(ad in istem for ad in _adlar(t)[:3])
    deger = t["dogrulama"]["cevap_kok"][0]
    kok = " ".join(t["dogrulama"]["kok"])
    cikti = {"kullanici": [f"şunu yapar mısın {kok}"] * 3, "asistan_soru": "Hangi değeri kullanayım?",
             "kullanici_cevap": f"{deger} olsun"}
    sonuc = kontrol(t, cikti)
    assert sonuc["genel"] == [], sonuc
    ors = ornekler(t, cikti, {})
    assert isinstance(ors[0]["araclar"][0], dict) and ors[0]["mesajlar"][-1]["tool_calls"]
    sft = disa_aktar.sft(ors[0]) if hasattr(disa_aktar, "sft") else None
    if sft:
        json.dumps(sft, ensure_ascii=False)


def test_arac_adi_sizintisi_yakalanir(ornek_tohumlar):
    t = next(x for x in ornek_tohumlar if x["hucre"]["karar"] == "sor")
    ad = t["karar_alanlari"]["hedef"]
    cikti = {"kullanici": [" ".join(t["dogrulama"]["kok"]) or "şunu yap"] * 3,
             "asistan_soru": f"{ad} için hangi değeri kullanayım?"}
    assert "kimlik_enum_sizintisi" in kontrol(t, cikti)["genel"]
