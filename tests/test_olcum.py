"""Ölçüm betiğinin akıl sağlığı: altın model her metrikte tam, aptal model sorma metriklerinde sıfır."""
import json
from pathlib import Path

from harness.olcum import arka_altin, arka_hep_cagir, olc


def test_kayit_kimligi_birebir_eslesir():
    from harness.olcum import arguman_karsilastir
    altin = {"todo_id": "to_101"}
    assert arguman_karsilastir(altin, altin)["tam"]
    for deger in ("TO_101", "to_102", "to_101 "):
        assert not arguman_karsilastir(altin, {"todo_id": deger})["tam"]


def test_ilk_karar_bos_hata_ve_iddia():
    from harness.olcum import karar_noktalari, puanla
    o = {"ornek_id": "test", "sistem": "", "hucre": {"karar": "kapsam_disi"},
         "mesajlar": [{"role": "user"}, {"role": "user"}, {"role": "assistant"}]}
    n, = karar_noktalari(o)
    assert n["tur"] == "ilk" and n["j"] == 2
    for t, tur in [({"content": "  "}, "bos"), ({"_hata": "timeout"}, "hata"),
                   ({"content": "Siparişini verdim."}, "metin")]:
        p = puanla(o, n, t)
        assert not p["davranis_dogru"] and p["tahmin"] == tur


def test_soru_hedefi_ve_ofset():
    from harness.olcum import karar_noktalari, puanla, _deger_esit
    o = {"ornek_id": "test", "sistem": "", "hucre": {"karar": "sor"},
         "karar_alanlari": {"eksik": ["start.saat"]},
         "mesajlar": [{"role": "user"}, {"role": "assistant"}]}
    n, = karar_noktalari(o)
    assert puanla(o, n, {"content": "Maalesef saat eksik, kaçta olsun?"})["alan_ipucu"]
    assert not puanla(o, n, {"content": "Nerede olsun?"})["alan_ipucu"]
    t = "2026-12-26T09:30:00"
    assert not _deger_esit(t + "+03:00", t + "+00:00")
    assert not _deger_esit(t + "+03:00", t)
    assert _deger_esit(t + "Z", t + "+00:00")


def test_gecersiz_arguman_tam_cagri_olamaz():
    from harness.olcum import karar_noktalari, puanla
    def cevap(arg):
        return {"role": "assistant", "tool_calls": [{"function": {"name": "a", "arguments": arg}}]}
    o = {"ornek_id": "test", "sistem": "", "hucre": {"karar": "cagir"},
         "araclar": [{"function": {"name": "a", "parameters": {}}}],
         "mesajlar": [{"role": "user"}, cevap({})]}
    n, = karar_noktalari(o)
    assert puanla(o, n, cevap("{}"))["tam_cagri"]
    for arg in ("{", "[]", "null"):
        assert not puanla(o, n, cevap(arg))["tam_cagri"]

VERI = [json.loads(x) for x in (Path(__file__).parent.parent / "runs" / "smoke3d" / "final.jsonl").read_text(encoding="utf-8").splitlines()]


def test_altin_model_tam_puan():
    p = olc(VERI, arka_altin, 1)
    assert all(x["davranis_dogru"] for x in p)
    assert all(x.get("arguman_tam", True) and not x.get("uydurdu") for x in p)


def test_hep_cagiran_model_hic_sormaz_ve_uydurur():
    p = olc(VERI, arka_hep_cagir, 1)
    gerek = [x for x in p if x["altin"] == "sor"]
    assert gerek and all(x["tahmin"] == "cagir" and x["uydurdu"] for x in gerek)


def test_nezaket_sorusu_acik_istek_sayilmaz():
    from harness.olcum import davranis
    assert davranis({"content": "Etkinliği 13:00'e ekledim. Başka bir şey ister misiniz?"}) == "metin"
    assert davranis({"content": "Maalesef taksi çağıramıyorum. Başka nasıl yardımcı olabilirim?"}) == "metin"
    assert davranis({"content": "Saat kaçta olsun?"}) == "sor"
    assert davranis({"content": "İki kayıt buldum: 10:00 ve 14:00. Hangisini iptal edeyim?"}) == "sor"


def test_bootstrap_kumesi_tohum_duzeyinde():
    from harness.olcum import _kume_anahtari
    assert _kume_anahtari({"ornek_id": "degerlendirme1-00012-2"}) == "degerlendirme1-00012"
    assert _kume_anahtari({"ornek_id": "massive-4137-evet"}) == "massive-4137"
    # varyantsız kimlik: her örnek kendi kümesi (eski hata: "bagimsiz1" altında 75 örnek toplanıyordu)
    assert _kume_anahtari({"ornek_id": "bagimsiz1-001"}) == "bagimsiz1-001"
    assert _kume_anahtari({"ornek_id": "x-1-0", "seed_id": "tohum-9"}) == "tohum-9"
