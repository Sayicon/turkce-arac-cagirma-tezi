import json

import pytest

from harness.olcum import karar_noktalari, puanla
from scripts.arac_sec import sec
from scripts.onarim_tani import TURLER, boz


def ornek(ad):
    p = {"type": "object", "properties": {"id": {"type": "string"}},
         "required": ["id"], "additionalProperties": False}
    araclar = [{"type": "function", "function": {"name": a, "description": a, "parameters": p}}
               for a in ("a", "b", "c")]
    cagri = {"id": "1", "type": "function", "function": {"name": ad, "arguments": '{"id":"42"}'}}
    return {"ornek_id": ad, "sistem": "", "araclar": araclar, "hucre": {"karar": "cagir"},
            "mesajlar": [{"role": "user", "content": "42'yi bul"},
                         {"role": "assistant", "tool_calls": [cagri], "content": ""}]}


def test_etiket_siralamayi_etkilemez():
    def sirala(sorular, kartlar):
        assert sorular == ["42'yi bul"]
        assert kartlar == {"a": "a", "b": "b", "c": "c"}
        return [["c", "a", "b"]]

    veri = [ornek(a) | {"massive_gt": {a: {"id": ["42"]}}} for a in ("a", "b")]
    x, y = sec(veri, 2, sirala)
    assert x["araclar"] == y["araclar"] == veri[0]["araclar"][::2]
    # Listede bulunmayan aracı tahmin etse bile çağrı çalıştırılamaz.
    assert not puanla(y, karar_noktalari(y)[0], y["mesajlar"][-1])["tam_cagri"]


@pytest.mark.parametrize("tur", TURLER)
def test_onarim_yalniz_son_karar(tur):
    kaynak = ornek("a")
    o = boz(kaynak, tur)
    assert kaynak == ornek("a")
    nokta, = karar_noktalari(o)
    assert nokta["tur"] == "sonuc_sonrasi"
    hatali, sonuc = nokta["onek"][-2:]
    assert json.loads(sonuc["content"])["error"]["code"] == o["hata_kodu"]
    assert not puanla(o, nokta, hatali)["tam_cagri"]
    assert puanla(o, nokta, kaynak["mesajlar"][-1])["tam_cagri"]
