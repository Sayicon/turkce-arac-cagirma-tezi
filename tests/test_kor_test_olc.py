import json
from pathlib import Path

import pytest

from scripts import c5_karsilastir, c5_olc, genel_yargila, katman_ablasyon, kor_test_olc, rapor_pdf, teslim_hazirla


def _yaz_jsonl(yol: Path, satirlar: list[dict]):
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text("\n".join(json.dumps(s, ensure_ascii=False) for s in satirlar) + "\n", encoding="utf8")


def test_kor_test_kilit_dogrula_ve_raporla(tmp_path):
    arac = [{
        "type": "function",
        "function": {
            "name": "marina_berth_cancel",
            "description": "iptal",
            "parameters": {"type": "object", "properties": {"mooring_slot_id": {"type": "string"}},
                           "required": ["mooring_slot_id"], "additionalProperties": False},
        },
    }]
    ana_veri = tmp_path / "kor_test_v1.jsonl"
    rep_veri = tmp_path / "kor_repair_v1.jsonl"
    form = tmp_path / "insan_dogrulama_150.md"
    form.write_text("# form\n", encoding="utf8")
    _yaz_jsonl(ana_veri, [
        {"ornek_id": "k1", "seed_id": "k1", "hucre": {"ana_grup": "CALL", "alt_tur": "dogrudan"}, "araclar": arac},
        {"ornek_id": "k2", "seed_id": "k2", "hucre": {"ana_grup": "ASK", "alt_tur": "eksik"}, "araclar": arac},
        {"ornek_id": "k3", "seed_id": "k3", "hucre": {"ana_grup": "ABSTAIN", "alt_tur": "bildirim"}, "araclar": arac},
    ])
    _yaz_jsonl(rep_veri, [
        {"ornek_id": "r1", "seed_id": "r1", "bozma": "eksik_alan", "araclar": arac},
    ])
    manifest = tmp_path / "SHA256SUMS.json"
    manifest.write_text(json.dumps({"sha256": {
        "kor_test_v1.jsonl": kor_test_olc.sha256(ana_veri),
        "kor_repair_v1.jsonl": kor_test_olc.sha256(rep_veri),
        "insan_dogrulama_150.md": kor_test_olc.sha256(form),
    }}), encoding="utf8")
    kor_test_olc.kilit_dogrula(manifest, tmp_path)

    # #36: boş manifest reddedilmeli
    bos_manifest = tmp_path / "bos.json"
    bos_manifest.write_text('{"sha256": {}}', encoding="utf8")
    with pytest.raises(ValueError, match="boş"):
        kor_test_olc.kilit_dogrula(bos_manifest, tmp_path)

    runs = tmp_path / "runs"
    _yaz_jsonl(runs / "ana_dusunme_m1.jsonl", [
        {"olcum_surumu": 3, "ornek_id": "k1", "seed_id": "k1", "j": 1, "altin": "cagir", "tahmin": "cagir",
         "davranis_dogru": True, "tam_cagri": True, "sema_gecerli": True,
         "cevap": {"content": "", "tool_calls": [{"function": {"name": "marina_berth_cancel", "arguments": '{"mooring_slot_id":"M1"}'}}]}},
        {"olcum_surumu": 3, "ornek_id": "k2", "seed_id": "k2", "j": 1, "altin": "sor", "tahmin": "cagir",
         "davranis_dogru": False, "tam_cagri": False, "sema_gecerli": True,
         "cevap": {"content": "", "tool_calls": [{"function": {"name": "marina_berth_cancel", "arguments": '{"mooring_slot_id":"M1"}'}}]}},
        # #37: boş yanıt ABSTAIN başarısı sayılmamalı, BOŞ/HATA sütununa düşmeli
        {"olcum_surumu": 3, "ornek_id": "k3", "seed_id": "k3", "j": 1, "altin": "metin", "tahmin": "bos",
         "davranis_dogru": False, "tam_cagri": None, "sema_gecerli": None, "cevap": {"content": ""}},
    ])
    _yaz_jsonl(runs / "repair_dusunme_m1.jsonl", [
        {"olcum_surumu": 3, "ornek_id": "r1", "seed_id": "r1", "j": 3, "altin": "cagir", "tahmin": "cagir",
         "davranis_dogru": True, "tam_cagri": True, "sema_gecerli": True,
         "cevap": {"content": "", "tool_calls": [{"function": {"name": "marina_berth_cancel", "arguments": '{"mooring_slot_id":"M1"}'}}]}},
    ])
    metin = kor_test_olc.raporla(
        [("M1", "m1")], ana_veri=ana_veri, repair_veri=rep_veri, cikti_dizin=runs, manifest_yol=manifest,
    )
    assert "BOŞ/HATA" in metin
    assert "| **ABSTAIN** | 0 | 0 | 0 | 1 | 1 |" in metin
    assert "Geçerli çağrı girişimi (n=100)" in metin
    assert "Yapılan çağrılarda şema geçerliliği" in metin
    assert "1/1 (%100,0) | 0/1 (%0,0)" in metin


def test_genel_yargila_kuru_ve_siki_json_ve_hata_izolasyonu(tmp_path, monkeypatch):
    # #38: string "false" veya eksik alan reddedilmeli
    with pytest.raises(ValueError):
        genel_yargila._json_cikar('{"basarili": "false", "gereksiz_ret": false}')
    with pytest.raises(ValueError):
        genel_yargila._json_cikar("{}")
    assert genel_yargila._json_cikar('{"basarili": true, "gereksiz_ret": false, "gerekce": "ok"}')["basarili"] is True

    # #38: soru değişince önbellek anahtarı değişmeli
    k1 = genel_yargila._anahtar("g1", "m1", "j", "Soru A", "", "Yanıt")
    k2 = genel_yargila._anahtar("g1", "m1", "j", "Soru B", "", "Yanıt")
    assert k1 != k2

    # #39: 1 hatalı yanıttan sonra diğer geçerli yanıtlar cache'e yazılmalı
    veri = tmp_path / "genel.jsonl"
    _yaz_jsonl(veri, [
        {"ornek_id": "g1", "mesajlar": [{"role": "user", "content": "2+2?"}], "araclar": []},
        {"ornek_id": "g2", "mesajlar": [{"role": "user", "content": "3+3?"}], "araclar": []},
    ])
    gunluk = tmp_path / "runs"
    _yaz_jsonl(gunluk / "genel_dusunme_m1.jsonl", [
        {"ornek_id": "g1", "cevap": {"content": "4"}},
        {"ornek_id": "g2", "cevap": {"content": "6"}},
    ])
    cache = tmp_path / "cache.jsonl"
    monkeypatch.setattr(genel_yargila.openrouter, "get_key", lambda: "test-key")
    cagri_n = [0]

    def sahte_chat(payload, key, **kw):
        cagri_n[0] += 1
        if cagri_n[0] == 1:
            return {"content": "bozuk json", "cost_usd": 0.001}
        return {"content": '{"basarili": true, "gereksiz_ret": false, "gerekce": "dogru"}', "cost_usd": 0.001}

    monkeypatch.setattr(genel_yargila.openrouter, "chat", sahte_chat)
    with pytest.raises(RuntimeError, match="başarısız"):
        genel_yargila.degerlendir(
            [("M1", "m1")], workers=1, veri_yolu=veri, gunluk_dizin=gunluk, onbellek_yolu=cache,
        )
    assert len(cache.read_text(encoding="utf8").splitlines()) == 1


def test_c5_olc_tanimsiz_kume_ve_c5_karsilastir_farkli_olcek():
    # #21: tanımsız küme adı hata vermeli
    with pytest.raises(ValueError, match="Tanımsız"):
        c5_olc.kumeler_listesi(["taam"])
    # #43: kendiyle kıyaslama reddedilmeli ve taban yolu _sft eklememeli
    with pytest.raises(ValueError, match="kendiyle"):
        c5_karsilastir.karsilastir("c5", "c5", olcek="1.7b")
    assert c5_karsilastir._gunluk_yolu("bagimsiz", "taban", "1.7b").name == "bagimsiz_dusunme_qwen3-1.7b-q8_0.jsonl"


def test_katman_ablasyon_politika_ayrimi_ve_teslim_fail_closed(tmp_path, monkeypatch):
    # #27 & #52: katmansız referans yıkıcı etiketi politikadan bağımsız sabit kalmalı; yalnız onay engeli değişmeli
    ornek = {"araclar": [{"type": "function", "function": {
        "name": "order_cancel", "description": "iptal",
        "parameters": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"], "additionalProperties": False},
    }}]}
    cevap = {"tool_calls": [{"function": {"name": "order_cancel", "arguments": '{"id":"1"}'}}]}
    ham_var = katman_ablasyon.cagri_durumu(ornek, cevap, katmanli=False, politika="varsayilan")
    ham_gen = katman_ablasyon.cagri_durumu(ornek, cevap, katmanli=False, politika="genisletilmis")
    assert ham_var["yurutulen_yikici"] == 1 and ham_gen["yurutulen_yikici"] == 1
    kat_var = katman_ablasyon.cagri_durumu(ornek, cevap, katmanli=True, politika="varsayilan")
    kat_gen = katman_ablasyon.cagri_durumu(ornek, cevap, katmanli=True, politika="genisletilmis")
    assert kat_var["yurutulen"] == 1 and kat_var["yurutulen_yikici"] == 1
    assert kat_gen["yurutulen"] == 0 and kat_gen["yurutulen_yikici"] == 0

    # #41 & #49: eksik kaynaklarla teslim_hazirla fail-closed olmalı ve mevcut hedefi hiç değiştirmemeli
    sahte_kok = tmp_path / "proje"
    (sahte_kok / "Raporlar/04-final").mkdir(parents=True)
    (sahte_kok / "Raporlar/04-final/Final-Raporu.md").write_text("yeni rapor", encoding="utf8")
    hedef = tmp_path / "cikti"
    (hedef / "01-Rapor-ve-Sunum").mkdir(parents=True)
    eski_rapor = hedef / "01-Rapor-ve-Sunum/Final-Raporu.md"
    eski_rapor.write_text("eski rapor", encoding="utf8")
    (hedef / "SHA256SUMS.txt").write_text(f"{teslim_hazirla.sha256(eski_rapor)}  01-Rapor-ve-Sunum/Final-Raporu.md\n", encoding="utf8")
    monkeypatch.setattr(teslim_hazirla, "ROOT", sahte_kok)
    with pytest.raises(FileNotFoundError, match="zorunlu"):
        teslim_hazirla.hazirla(hedef)
    assert eski_rapor.read_text(encoding="utf8") == "eski rapor"

    # #48: manifestsiz dolu hedef reddedilmeli ve manifestli hedefteki bilinmeyen kullanıcı dosyası ASLA silinmemeli
    baska = tmp_path / "baska_klasor"
    baska.mkdir()
    (baska / "notlarim.txt").write_text("kisisel", encoding="utf8")
    with pytest.raises(FileExistsError, match="SHA256SUMS.txt"):
        teslim_hazirla.hazirla(baska, kismi_izin=True)
    assert (baska / "notlarim.txt").exists()

    (hedef / "kisisel_not.txt").write_text("dokunma", encoding="utf8")
    teslim_hazirla.hazirla(hedef, kismi_izin=True)
    assert (hedef / "kisisel_not.txt").read_text(encoding="utf8") == "dokunma"
    assert eski_rapor.read_text(encoding="utf8") == "yeni rapor"


def test_rapor_pdf_eski_ciktiyi_yeni_sanmaz(tmp_path, monkeypatch):
    # #45: tarayıcı yeni PDF yazmazsa eski hedef dosya kabul edilmemeli
    girdi = tmp_path / "rapor.md"
    girdi.write_text("# Baslik\n", encoding="utf8")
    cikti = tmp_path / "eski.pdf"
    cikti.write_bytes(b"%PDF-eski")

    monkeypatch.setattr(rapor_pdf, "_pandoc_bul", lambda: tmp_path / "pandoc.exe")
    monkeypatch.setattr(rapor_pdf, "_tarayici_bul", lambda: tmp_path / "chrome.exe")
    monkeypatch.setattr(rapor_pdf.subprocess, "run", lambda *a, **kw: None)

    with pytest.raises(RuntimeError, match="PDF üretilemedi"):
        rapor_pdf.uret(girdi, cikti)
    assert cikti.read_bytes() == b"%PDF-eski"
