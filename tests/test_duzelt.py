import collections
import json
import random

import pytest
from jsonschema import Draft202012Validator

from harness import disa_aktar
from harness.duzelt import boz
from harness.generate import ornekler
from harness.seeds import tohumlar
from harness.tools import sema


@pytest.fixture(scope="module")
def ornek_tohumlar(arac_havuzu):
    return tohumlar(150, "test_duzelt", rng_seed=11, kume="v4_duzelt")


def _semalar(t):
    return {(a["function"]["name"] if isinstance(a, dict) else a): (a if isinstance(a, dict) else sema(a))
            for a in t["araclar"]}


def test_tur_cesitliligi_ve_iki_kaynak(ornek_tohumlar):
    turler = collections.Counter(t["hucre"]["duzelt"] for t in ornek_tohumlar)
    assert {"eksik", "alan_adi", "arac"} <= set(turler) and len(turler) >= 4
    assert any(isinstance(t["araclar"][0], str) for t in ornek_tohumlar)  # bizim araçlar
    assert any(isinstance(t["araclar"][0], dict) for t in ornek_tohumlar)  # çeşitlilik havuzu


def test_yanlis_cagri_hatali_dogru_cagri_gecerli(ornek_tohumlar):
    for t in ornek_tohumlar:
        sem = _semalar(t)
        i = next(j for j, a in enumerate(t["iskelet"]) if a.get("egitim_disi"))
        yanlis = t["iskelet"][i]["cagrilar"][0]
        hata = t["iskelet"][i + 1]["sonuc"]
        from harness.calisma import dogrula
        assert hata == dogrula({"function": yanlis}, sem)
        dogru = t["iskelet"][i + 2]["cagrilar"][0]
        assert hata["ok"] is False and hata["error"]["message"]
        ps = sem[dogru["name"]]["function"]["parameters"]
        assert not list(Draft202012Validator(ps).iter_errors(dogru["arguments"]))
        if yanlis["name"] in sem:  # yanlış ad değilse şema gerçekten reddetmeli
            assert list(Draft202012Validator(ps | {"additionalProperties": False}).iter_errors(yanlis["arguments"])) \
                or yanlis["arguments"] != dogru["arguments"]
        else:
            assert t["hucre"]["duzelt"] == "arac"


def test_boz_enum_ve_tip():
    s = {"type": "function", "function": {"name": "hava", "parameters": {"type": "object", "properties": {
        "birim": {"type": "string", "enum": ["c", "f"]}, "gun": {"type": "integer"}}, "required": ["birim"]}}}
    rng = random.Random(0)
    t, _, y, h = boz(rng, s, {"birim": "c", "gun": 3}, set(), turler=["enum"])
    assert t == "enum" and y["birim"] not in ["c", "f"] and "c, f" in h["error"]["message"]
    t, _, y, h = boz(rng, s, {"birim": "c", "gun": 3}, set(), turler=["tip"])
    assert y["gun"] == "3" and h["error"]["code"] == "invalid_argument"


def test_ornek_isareti_disa_aktarim_ve_dpo(ornek_tohumlar):
    t = next(x for x in ornek_tohumlar if isinstance(x["araclar"][0], dict))
    cikti = {"kullanici": [" ".join(t["dogrulama"]["kok"]) or "yap"] * 3}
    o = ornekler(t, cikti, {})[0]
    yanlis = [m for m in o["mesajlar"] if m.get("egitim_disi")]
    assert len(yanlis) == 1 and yanlis[0]["tool_calls"]
    s = disa_aktar.sft(o, dusunce="dogal")
    karar = s["messages"][disa_aktar.karar_sirasi(o)]
    assert not karar.get("egitim_disi") and karar["reasoning_content"].startswith("Önceki çağrım hata verdi")
    d = disa_aktar.dpo(o, random.Random(0))
    red = d["rejected"][0]["tool_calls"][0]["function"]
    assert red["name"] == yanlis[0]["tool_calls"][0]["function"]["name"]
    assert red["arguments"] == json.loads(yanlis[0]["tool_calls"][0]["function"]["arguments"])
