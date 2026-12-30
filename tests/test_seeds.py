import collections
import json
import random

from jsonschema import Draft202012Validator

from harness.seeds import KARAR_AGIRLIK, tohum, tohumlar
from harness.tools import YALNIZ_PC, sema

N = 600
TOHUMLAR = tohumlar(N, "t", rng_seed=42)


def _semalar(t):
    terfi = collections.defaultdict(list)
    for d in t["sema_degisiklikleri"]:
        terfi[d["arac"]].append(d["terfi"])
    return {a: sema(a, terfi[a])["function"]["parameters"] for a in t["araclar"]}


def test_her_karar_kurulabiliyor():
    for karar in KARAR_AGIRLIK:
        for i in range(30):
            tohum(random.Random(i), f"k-{i}", karar)


def test_cagri_argumanlari_semaya_uyar_ve_arac_sunulmus():
    for t in TOHUMLAR:
        semalar = _semalar(t)
        for adim in t["iskelet"]:
            for c in adim.get("cagrilar", []):
                assert c["name"] in semalar, (t["seed_id"], c["name"])
                hatalar = [e.message for e in Draft202012Validator(semalar[c["name"]]).iter_errors(c["arguments"])]
                assert not hatalar, (t["seed_id"], c, hatalar)


def test_iskelet_tutarli():
    for t in TOHUMLAR:
        isk = t["iskelet"]
        assert isk[0] == {"rol": "user", "slot": "kullanici"}
        assert isk[-1].get("slot") in ("son_mesaj", "asistan_soru"), t["seed_id"]
        for i, adim in enumerate(isk):
            if "cagrilar" in adim:
                sonraki = [a["name"] for a in isk[i + 1:i + 1 + len(adim["cagrilar"])]]
                assert sonraki == [c["name"] for c in adim["cagrilar"]], t["seed_id"]
        for slot in (a["slot"] for a in isk if "slot" in a):
            assert slot in t["yonerge"], (t["seed_id"], slot)


def test_karar_kurallari():
    for t in TOHUMLAR:
        h = t["hucre"]
        cagri_var = any("cagrilar" in a for a in t["iskelet"])
        if h["karar"] in ("sor", "devam"):
            assert h["ask_when_unsure"] and h["belirsizlik"] != "yok", t["seed_id"]
            assert t["dogrulama"]["soru_hedefi"], t["seed_id"]
        if h["karar"] == "varsay_bildir":
            assert not h["ask_when_unsure"] and t["dogrulama"]["varsayim_saat"], t["seed_id"]
        if h["karar"] in ("kapsam_disi", "sohbet"):
            assert not cagri_var
        if h["karar"] == "sor" and h["belirsizlik"] == "sema_eksik":
            assert not cagri_var  # eksik bilgide hiçbir çağrı yok
        if h["cihaz"] == "telefon":
            assert not set(t["araclar"]) & YALNIZ_PC


def test_dagilim_hedefe_yakin():
    sayim = collections.Counter(t["hucre"]["karar"] for t in TOHUMLAR)
    toplam = sum(KARAR_AGIRLIK.values())
    for karar, w in KARAR_AGIRLIK.items():
        assert abs(sayim[karar] / N - w / toplam) < 0.05, (karar, sayim[karar])


def test_json_serilestirilebilir_ve_tekrarlanabilir():
    json.dumps(TOHUMLAR, ensure_ascii=False)
    assert tohumlar(20, "t", 42) == TOHUMLAR[:20]


def test_heldout_yalniz_degerlendirmede_ve_semaya_uyar():
    from harness.tools import HELDOUT
    egitim = tohumlar(400, "e", rng_seed=3)
    assert not any(set(t["araclar"]) & set(HELDOUT) for t in egitim)
    deg = tohumlar(400, "d", rng_seed=3, bolum="degerlendirme")
    ho = [t for t in deg if t["hucre"].get("heldout")]
    assert 0.25 < len(ho) / len(deg) < 0.45
    kipler = collections.Counter(t["hucre"]["karar"] for t in ho)
    assert set(kipler) == {"cagir", "sor", "kapsam_disi"}, kipler
    for t in ho:
        arac = t["hucre"]["alan"].split(":")[1]
        assert (arac in t["araclar"]) == (t["hucre"]["karar"] != "kapsam_disi"), t["seed_id"]
        for c in (c for a in t["iskelet"] for c in a.get("cagrilar", [])):
            assert not list(Draft202012Validator(HELDOUT[c["name"]]["function"]["parameters"]).iter_errors(c["arguments"]))
