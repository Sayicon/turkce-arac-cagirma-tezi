"""v2'de olmayan hata sonuçlarına dalga (kume="v2_hata"): conflict / unavailable."""
import collections

from jsonschema import Draft202012Validator

from harness.seeds import tohumlar
from tests.test_bosluk import _cagrilar, _duz
from tests.test_seeds import _semalar

TOHUMLAR = tohumlar(300, "h", rng_seed=12, kume="v2_hata")


def test_uc_hata_turu_var():
    sayim = collections.Counter(t["hucre"].get("hata") for t in TOHUMLAR)
    assert set(sayim) == {"conflict", "unavailable"} and min(sayim.values()) >= 60, sayim


def test_semaya_uyar():
    for t in TOHUMLAR:
        semalar = _semalar(t)
        for c in _cagrilar(t):
            assert not list(Draft202012Validator(semalar[c["name"]]).iter_errors(c["arguments"])), (t["seed_id"], c)


def test_hata_sonucu_sozlesmeye_uyar_ve_olumsuz_ister():
    for t in TOHUMLAR:
        hatalar = [a["sonuc"] for a in t["iskelet"] if a["rol"] == "tool" and not a["sonuc"]["ok"]]
        assert len(hatalar) == 1 and hatalar[0]["error"]["code"] == t["hucre"]["hata"]
        devam = any(a.get("slot") == "kullanici_cevap" for a in t["iskelet"])
        # cakisma-devam başarıyla biter; diğerleri hata mesajıyla
        assert t["dogrulama"]["olumsuz"] is not devam, t["seed_id"]
        assert t["iskelet"][-1].get("slot") == "son_mesaj"


def test_kimlikler_onceki_sonuctan():
    for t in TOHUMLAR:
        gorulen = set()
        for a in t["iskelet"]:
            for c in a.get("cagrilar", []):
                for alan in ("event_id", "todo_id"):
                    if alan in c["arguments"]:
                        assert c["arguments"][alan] in gorulen, (t["seed_id"], c)
            if "sonuc" in a:
                gorulen |= {str(v) for v in _duz(a["sonuc"])}
