from collections import defaultdict

import json

import pytest

from harness.olcum import karar_noktalari, puanla, _cagrilar
from scripts.c5_tani import egitim, etiketle
from scripts.niyet_tani import ornekler


def test_karsit_niyetler():
    gruplar = defaultdict(dict)
    for o in ornekler():
        n, = karar_noktalari(o)
        yanit = n["altin"]
        puan = puanla(o, n, yanit)
        assert puan["davranis_dogru"]
        tur = o["ornek_id"].split("-")[-1]
        if tur in ("hedef", "liste"):
            assert puan["tam_cagri"]
        else:
            assert not _cagrilar(yanit)
        assert tur not in gruplar[o["seed_id"]]
        gruplar[o["seed_id"]][tur] = o
    assert len(gruplar) == 25
    for g in gruplar.values():
        assert set(g) == {"hedef", "eksik", "bildirim", "liste"}
        bildirim = g["bildirim"]["mesajlar"][0]["content"]
        assert "iptal" not in bildirim
        for o in g.values():
            assert o["araclar"] == g["bildirim"]["araclar"]
            assert o["mesajlar"][0]["content"].startswith(bildirim)
        (ad, arg), = _cagrilar(g["hedef"]["mesajlar"][-1])
        kod, = arg.values()
        assert ad.endswith("_cancel") and kod in bildirim
        assert kod in g["hedef"]["mesajlar"][0]["content"][len(bildirim):]


def test_etiket_kapsami():
    kayit = {"x-12-evet": {}, "x-12-hayir": {}, "x-123-evet": {}}
    assert etiketle(kayit, {"a": "12", "b": "123"}, "x-") == {"a": 2, "b": 1}
    for hatali in ("12", "12 12-evet 123", "12 123 124"):
        with pytest.raises(ValueError):
            etiketle(kayit, {"grup": hatali}, "x-")


def test_egitim_kok_neden_sayaclari(tmp_path):
    satirlar = [
        {
            "id": "w2c-1",
            "kaynak": "bilalabic/when2call",
            "tools": [],
            "messages": [
                {"role": "user", "content": "[1, 2, 3] dizisinde toplamı bul."},
                {"role": "assistant", "content": "Üzgünüm, hesaplama yapamıyorum çünkü araç yok."},
            ],
        },
        {
            "id": "xlam-1",
            "kaynak": "bilalabic/xlam",
            "tools": [{"type": "function", "function": {"name": "foo"}}],
            "messages": [
                {"role": "user", "content": "İki kez çalıştır."},
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {"id": "c1", "type": "function", "function": {"name": "foo", "arguments": {"x": 1}}},
                        {"id": "c2", "type": "function", "function": {"name": "foo", "arguments": {"x": 1}}},
                    ],
                },
            ],
        },
        {
            "id": "egitim_01-1",
            "kaynak": "cekirdek",
            "tools": [{"type": "function", "function": {"name": "calendar_list_events"}}],
            "messages": [
                {"role": "user", "content": "Yarınki toplantıyı iptal et."},
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {"id": "c1", "type": "function", "function": {"name": "calendar_list_events", "arguments": {}}}
                    ],
                },
            ],
        },
    ]
    yol = tmp_path / "ornek.jsonl"
    yol.write_text("\n".join(json.dumps(s, ensure_ascii=False) for s in satirlar) + "\n", encoding="utf8")
    say = egitim(yol)
    assert say["aday"] == 3
    assert say["w2c_aracsiz"] == 1
    assert say["w2c_aracsiz_ret"] == 1
    assert say["w2c_mantik_ret"] == 1
    assert say["xlam_coklu"] == 1
    assert say["xlam_ayni_arac_coklu"] == 1
    assert say["xlam_tekrar"] == 1
    assert say["ilk_iptal_liste"] == 1
