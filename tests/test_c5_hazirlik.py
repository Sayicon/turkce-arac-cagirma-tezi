import json
import random

import pytest

from harness import disa_aktar, generate, openrouter, validate
from harness.c5_tohum import NIYET_ALANLARI, korunan_arac_adlari
from harness.seeds import tohumlar
from scripts.c5_birlestir import birlestir
from scripts.c5_temizle import temizle


def test_c5_temizle_kurallari(tmp_path):
    arac_foo = {"type": "function", "function": {
        "name": "foo", "description": "test",
        "parameters": {"type": "object", "properties": {"x": {"type": "integer"}}, "required": ["x"]},
    }}
    uzun_araclar = [
        {"type": "function", "function": {"name": f"t_{i}", "description": "d", "parameters": {"type": "object", "properties": {}}}}
        for i in range(16)
    ]
    satirlar = [
        # 1) w2c aracsiz -> at
        {"id": "w2c-0", "kaynak": "bilalabic/when2call", "tools": [], "messages": [
            {"role": "user", "content": "Borsa verisi ver"},
            {"role": "assistant", "content": "Üzgünüm, erişimim yok."},
        ]},
        # 2) w2c mantik ret -> at
        {"id": "w2c-1", "kaynak": "bilalabic/when2call", "tools": [arac_foo], "messages": [
            {"role": "user", "content": "[1, 2, 3] listesinde toplamı bul."},
            {"role": "assistant", "content": "Üzgünüm, hesaplama yapamıyorum."},
        ]},
        # 3) w2c normal soru -> tut
        {"id": "w2c-2", "kaynak": "bilalabic/when2call", "tools": [arac_foo], "messages": [
            {"role": "user", "content": "foo çalıştır"},
            {"role": "assistant", "content": "x değerini paylaşır mısınız?"},
        ]},
        # 4) xlam birebir tekrar -> at
        {"id": "xlam-dup", "kaynak": "bilalabic/xlam", "tools": [arac_foo], "messages": [
            {"role": "user", "content": "foo 1"},
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "foo", "arguments": {"x": 1}}},
                {"id": "c2", "type": "function", "function": {"name": "foo", "arguments": {"x": 1}}},
            ]},
        ]},
        # 5-7) xlam ayni arac coklu (3 adet, kota=1 -> 1 tut, 2 at)
        *[
            {"id": f"xlam-multi-{i}", "kaynak": "bilalabic/xlam", "tools": [arac_foo], "messages": [
                {"role": "user", "content": f"foo {i} ve {i+1}"},
                {"role": "assistant", "content": "", "tool_calls": [
                    {"id": "c1", "type": "function", "function": {"name": "foo", "arguments": {"x": i}}},
                    {"id": "c2", "type": "function", "function": {"name": "foo", "arguments": {"x": i + 1}}},
                ]},
            ]}
            for i in range(3)
        ],
        # 8-10) cekirdek cesit 15+ arac cagrisiz (3 adet, kota=1 -> 1 tut, 2 at)
        *[
            {"id": f"egitim_cesit-{i}", "kaynak": "cekirdek", "tools": uzun_araclar, "messages": [
                {"role": "user", "content": "eksik bilgi"},
                {"role": "assistant", "content": "Detay verebilir misiniz?"},
            ]}
            for i in range(3)
        ],
        # 11) cekirdek maskeli onarim -> korunur
        {"id": "egitim_duzelt-1", "kaynak": "cekirdek", "tools": [arac_foo], "messages": [
            {"role": "user", "content": "foo 5"},
            {"role": "assistant", "content": "", "egitim_disi": True, "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "foo", "arguments": {}}},
            ]},
            {"role": "tool", "tool_call_id": "c1", "name": "foo",
             "content": json.dumps({"ok": False, "error": {"code": "missing_argument", "message": "x"}})},
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "c2", "type": "function", "function": {"name": "foo", "arguments": {"x": 5}}},
            ]},
        ]},
    ]
    girdi = tmp_path / "girdi.jsonl"
    girdi.write_text("\n".join(json.dumps(s, ensure_ascii=False) for s in satirlar) + "\n", encoding="utf8")
    hedef = tmp_path / "cikti"
    ozet = temizle(girdi, hedef, azami_ayni_arac=1, azami_cesit_uzun_cagrisiz=1, seed=7)
    assert ozet["girdi_satir"] == 11
    assert ozet["cikti_satir"] == 4
    assert ozet["atilan_satir"] == 7
    assert ozet["islem"]["at:w2c_aracsiz"] == 1
    assert ozet["islem"]["at:w2c_mantik_ret"] == 1
    assert ozet["islem"]["at:xlam_tekrar"] == 1
    assert ozet["islem"]["at:xlam_ayni_arac_coklu"] == 2
    assert ozet["islem"]["at:cesit_uzun_cagrisiz"] == 2
    assert ozet["denetim"]["cekirdek"]["maskeli"] == 1


def test_c5_tohumlar_ve_sifir_ortusme():
    korunan = korunan_arac_adlari()
    niyet_araclari = {f"{x[0]}_{ek}" for x in NIYET_ALANLARI for ek in ("cancel", "list")}
    assert not (niyet_araclari & korunan)

    for kume in ("c5_niyet", "c5_genel", "c5_kalabalik", "c5_hedef"):
        ts = tohumlar(30, f"test_{kume}", rng_seed=11, bolum="egitim", kume=kume)
        assert len(ts) == 30
        for t in ts:
            adlar = {a["function"]["name"] for a in t["araclar"] if isinstance(a, dict)}
            if kume in ("c5_niyet", "c5_kalabalik"):
                assert not (adlar & korunan), f"Korunan araç sızdı: {adlar & korunan}"
            if kume == "c5_kalabalik":
                assert 10 <= len(t["araclar"]) <= 28
                cagrilar = [c for a in t["iskelet"] for c in a.get("cagrilar", [])]
                assert len(cagrilar) == 1
            if kume == "c5_niyet" and t["hucre"]["islem"] == "hedef":
                cagrilar = [c["name"] for a in t["iskelet"] for c in a.get("cagrilar", [])]
                assert len(cagrilar) == 1 and cagrilar[0].endswith("_cancel")
            if kume == "c5_niyet" and t["hucre"]["islem"] == "liste":
                cagrilar = [c["name"] for a in t["iskelet"] for c in a.get("cagrilar", [])]
                assert len(cagrilar) == 1 and cagrilar[0].endswith("_list")
            if kume == "c5_genel" and t["hucre"]["alan"] == "c5_genel:hesap":
                assert t["dogrulama"].get("ret_yasak") is True
                assert t["dogrulama"].get("asistan_kok")
                assert "«240» sayısının yüzde «15»" not in t["yonerge"]["kullanici"]
            # Öğretmen istemi üretimi sorunsuz çalışmalı
            p = generate.payload(t, "test-model")
            assert len(p["messages"]) == 2


def test_c5_validate_ret_yasak_ve_asistan_kok():
    ts = tohumlar(20, "test_val", rng_seed=3, kume="c5_genel")
    hesap_t = next(t for t in ts if t["hucre"]["alan"] == "c5_genel:hesap")
    sonuc = hesap_t["dogrulama"]["asistan_kok"][0]
    soru_kullanici = ["Bu hesabı yapar mısın?", "Sonucu kaç ediyor?", "Hesaplar mısın lütfen?"]

    # Gereksiz ret yakalanmalı
    k_ret = validate.kontrol(hesap_t, {"kullanici": soru_kullanici, "son_mesaj": "Üzgünüm, hesaplama yapamıyorum çünkü aracım yok."})
    assert "gereksiz_ret" in k_ret["genel"]
    assert "asistan_sonuc_eksik" in k_ret["genel"]

    # Doğru doğrudan yanıt geçmeli + SFT dönüşümü çalışmalı
    cikti = {"kullanici": soru_kullanici, "son_mesaj": f"Sonuç {sonuc} eder."}
    k_ok = validate.kontrol(hesap_t, cikti)
    assert k_ok["genel"] == []
    ornekler = generate.ornekler(hesap_t, cikti, {"ogretmen": "test"})
    assert len(ornekler) == 3
    sft_row = disa_aktar.sft(ornekler[0], dusunce="dogal", rng=random.Random(0))
    assert sft_row["messages"][-1]["role"] == "assistant"


def test_openrouter_butce_ve_kuru_tahmin():
    g = openrouter.govde_hazirla({"model": "x", "thinking": False, "messages": []})
    assert "thinking" not in g
    assert g["reasoning"] == {"enabled": False}

    assert openrouter.maliyet_hesapla({"cost": 0.0123}) == pytest.approx(0.0123)
    assert openrouter.maliyet_hesapla({"prompt_tokens": 1_000_000, "completion_tokens": 1_000_000}, (1.0, 2.0)) == pytest.approx(3.0)

    b = openrouter.ButceTakipci(0.50)
    b.kontrol()
    b.ekle(0.30)
    b.kontrol()
    b.ekle(0.25)
    with pytest.raises(openrouter.ButceAsildi):
        b.kontrol()

    ts = tohumlar(40, "pilot", rng_seed=0, kume="c5_hedef")
    tahmin = openrouter.kuru_tahmin(ts, generate.payload, "deepseek/deepseek-chat")
    assert tahmin["tohum"] == 40
    assert tahmin["tahmini_girdi_token"] > 0
    assert tahmin["tahmini_maliyet_usd"] > 0


def test_c5_birlestir_ve_sizinti_korumasi(tmp_path):
    arac_temiz = {"type": "function", "function": {
        "name": "locker_cancel", "description": "iptal",
        "parameters": {"type": "object", "properties": {"locker_id": {"type": "string"}}, "required": ["locker_id"], "additionalProperties": False},
    }}
    temiz_satir = {
        "id": "egitim_01-1", "kaynak": "cekirdek", "tools": [arac_temiz],
        "messages": [
            {"role": "user", "content": "LC-100 iptal"},
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "locker_cancel", "arguments": {"locker_id": "LC-100"}}}
            ]},
        ],
    }
    temiz_yol = tmp_path / "temiz.jsonl"
    temiz_yol.write_text(json.dumps(temiz_satir, ensure_ascii=False) + "\n", encoding="utf8")

    # Geçerli yeni örnek
    yeni_ornek = {
        "ornek_id": "c5_dalga_ds-00000-0", "seed_id": "c5_dalga_ds-00000",
        "hucre": {"karar": "cagir", "alan": "c5_niyet:locker", "islem": "hedef"},
        "sistem": "Sen kullanıcının kişisel asistanısın.",
        "araclar": [arac_temiz],
        "mesajlar": [
            {"role": "user", "content": "LC-200 iptal"},
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "locker_cancel", "arguments": "{\"locker_id\": \"LC-200\"}"}}
            ]},
        ],
    }
    eval_sentetik = tmp_path / "eval_sentetik.jsonl"
    eval_sentetik.write_text(
        json.dumps({"ornek_id": "e1", "mesajlar": [{"role": "user", "content": "Farklı bir değerlendirme cümlesi"}]}, ensure_ascii=False) + "\n",
        encoding="utf8",
    )
    dalga_yol = tmp_path / "dalga.jsonl"
    dalga_yol.write_text(json.dumps(yeni_ornek, ensure_ascii=False) + "\n", encoding="utf8")
    ozet = birlestir(temiz_yol, [dalga_yol], tmp_path / "hedef", seed=1, eval_yollari=[eval_sentetik])
    assert ozet["toplam_satir"] == 2
    assert ozet["yeni_satir"] == 1
    assert ozet["yeni_dagilim"]["c5_niyet/hedef"] == 1

    # Korunan değerlendirme aracı (print_cancel) sızarsa reddetmeli
    kotu_arac = {"type": "function", "function": {
        "name": "print_cancel", "description": "x",
        "parameters": {"type": "object", "properties": {"job_id": {"type": "string"}}, "required": ["job_id"]},
    }}
    kotu = dict(yeni_ornek, ornek_id="c5_kotu-1", araclar=[kotu_arac])
    kotu_yol = tmp_path / "kotu.jsonl"
    kotu_yol.write_text(json.dumps(kotu, ensure_ascii=False) + "\n", encoding="utf8")
    with pytest.raises(ValueError, match="Korunan"):
        birlestir(temiz_yol, [kotu_yol], tmp_path / "hedef2", seed=1, eval_yollari=[eval_sentetik])


def test_c5_olc_ve_karsilastir_kapilari(tmp_path, monkeypatch):
    from scripts import c5_olc
    from scripts.c5_karsilastir import karsilastir

    # Temiz checkout'ta özel data/bulk dosyaları olmadan çalışabilsin (#26)
    sentetik = []
    for ad, _ in c5_olc.GELISTIRME_KUMELERI:
        p = tmp_path / f"{ad}.jsonl"
        p.write_text("{}\n", encoding="utf8")
        sentetik.append((ad, str(p)))
    monkeypatch.setattr(c5_olc, "GELISTIRME_KUMELERI", sentetik)
    monkeypatch.setattr(c5_olc, "_bagimsiz_yol", lambda: tmp_path / "bagimsiz.jsonl")

    # Geliştirme listesinde kör test asla yer almamalı
    adlar = [a for a, _ in c5_olc.kumeler_listesi()]
    assert len(adlar) == 8
    assert all("kor" not in a for a in adlar)

    with pytest.raises(FileNotFoundError):
        karsilastir("olmayan_eski", "olmayan_yeni")


def test_adaptor_gguf_manifest_dogrula(tmp_path):
    from scripts.adaptor_gguf import manifest_dogrula, sha256

    z = tmp_path / "adaptor.zip"
    z.write_bytes(b"sahte-zip-icerigi")
    m = tmp_path / "adaptor.json"
    m.write_text(json.dumps({"ad": "adaptor", "sha": sha256(z)}), encoding="utf8")
    assert manifest_dogrula(z)["ad"] == "adaptor"

    m.write_text(json.dumps({"ad": "adaptor", "sha": "0" * 64}), encoding="utf8")
    with pytest.raises(ValueError, match="SHA-256"):
        manifest_dogrula(z)
