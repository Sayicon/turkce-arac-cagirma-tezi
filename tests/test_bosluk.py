"""v1'de eksik kalan araçlara hedefli dalga (kume="v1_bosluk")."""
import collections

from jsonschema import Draft202012Validator

from harness.seeds import BOSLUK_KURUCULAR, tohumlar
from harness.tools import YALNIZ_PC
from tests.test_seeds import _semalar

TOHUMLAR = tohumlar(400, "b", rng_seed=11, kume="v1_bosluk")
EKSIK_ARACLAR = {"file_search", "calendar_update_event", "calendar_find_free_time", "todo_delete", "alarm_delete"}


def _cagrilar(t):
    return [c for a in t["iskelet"] for c in a.get("cagrilar", [])]


def test_eksik_araclarin_hepsi_cagriliyor():
    sayim = collections.Counter(c["name"] for t in TOHUMLAR for c in _cagrilar(t))
    for arac in EKSIK_ARACLAR:
        assert sayim[arac] >= 30, (arac, sayim)


def test_semaya_uyar_ve_sunulmus():
    for t in TOHUMLAR:
        semalar = _semalar(t)
        for c in _cagrilar(t):
            assert c["name"] in semalar, (t["seed_id"], c["name"])
            assert not list(Draft202012Validator(semalar[c["name"]]).iter_errors(c["arguments"])), (t["seed_id"], c)


def test_iskelet_tutarli_ve_kimlikler_onceki_sonuctan():
    for t in TOHUMLAR:
        isk = t["iskelet"]
        assert isk[0] == {"rol": "user", "slot": "kullanici"}
        assert isk[-1].get("slot") in ("son_mesaj", "asistan_soru"), t["seed_id"]
        for slot in (a["slot"] for a in isk if "slot" in a):
            assert slot in t["yonerge"], (t["seed_id"], slot)
        gorulen = set()
        for a in isk:
            for c in a.get("cagrilar", []):
                for alan in ("event_id", "todo_id", "alarm_id"):
                    if alan in c["arguments"]:
                        assert c["arguments"][alan] in gorulen, (t["seed_id"], c)  # kimlik uydurulmaz
            if "sonuc" in a:
                gorulen |= {str(v) for v in _duz(a["sonuc"])}


def _duz(o):
    if isinstance(o, dict):
        for v in o.values():
            yield from _duz(v)
    elif isinstance(o, list):
        for v in o:
            yield from _duz(v)
    else:
        yield o


def test_red_sonucu_olumsuz_mesaj_ister():
    redler = [t for t in TOHUMLAR if any(a.get("sonuc", {}).get("ok") is False for a in t["iskelet"])]
    assert 0.15 < len(redler) / max(1, sum(1 for t in TOHUMLAR if t["hucre"]["islem"] == "sil")) < 0.45
    for t in redler:
        assert t["dogrulama"]["olumsuz"] and t["karar_alanlari"]["onay"] == "reddedildi"


def test_dosya_yalniz_pc():
    for t in TOHUMLAR:
        if "file_search" in t["araclar"] and t["hucre"]["alan"] == "dosya":
            assert t["hucre"]["cihaz"] == "pc"
        if t["hucre"]["cihaz"] == "telefon":
            assert not set(t["araclar"]) & YALNIZ_PC


def test_her_karar_var():
    assert set(collections.Counter(t["hucre"]["karar"] for t in TOHUMLAR)) == set(BOSLUK_KURUCULAR)
