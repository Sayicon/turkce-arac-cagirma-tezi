"""Tek kullanımlık nihai kör test şemaları, dağılımı ve sıfır-sızıntı testleri."""
import json
from collections import Counter
from pathlib import Path

import pytest

from harness import openrouter, validate
from harness.calisma import dogrula
from harness.c5_tohum import NIYET_ALANLARI, korunan_arac_adlari
from harness.kor_test import AILELER, KOR_ARACLAR, KOR_ARAC_ADLARI, kor_repair_plan, kor_test_plan
from harness.olcum import karar_noktalari, puanla
from harness.tools import HELDOUT, TOOLS
from scripts import kor_test_uret
from scripts.kor_test_uret import _insan_formu_yaz, _repair_dogallastir, _yargila_grup, calistir


def kor_test_envanter_ayrimi_dogrula(envanter_yollari: list[Path]) -> dict:
    """Fail-closed sıfır-kesişim denetimi: eksik envanter dosyasında veya aile/araç/parametre çakışmasında hata verir."""
    if not envanter_yollari:
        raise FileNotFoundError("Envanter yolu verilmedi")
    eksik = [str(p) for p in envanter_yollari if not p.exists()]
    if eksik:
        raise FileNotFoundError(f"Doğrulanamayan eksik envanter dosyaları: {eksik}")
    kor_param = {
        k for t in KOR_ARACLAR.values()
        for k in (t["function"]["parameters"].get("properties") or {})
    }
    aile_onek = tuple(f"{a}_" for a in AILELER)
    arac_cakisma, onek_cakisma, param_cakisma = set(), set(), set()
    for p in envanter_yollari:
        for l in p.read_text(encoding="utf8").splitlines():
            if not l.strip():
                continue
            o = json.loads(l)
            for t in (o.get("araclar") or o.get("tools") or []):
                if not isinstance(t, dict) or "function" not in t:
                    continue
                ad = t["function"]["name"]
                if ad in KOR_ARAC_ADLARI:
                    arac_cakisma.add((str(p), ad))
                if ad.startswith(aile_onek):
                    onek_cakisma.add((str(p), ad))
                for pk in (t["function"].get("parameters", {}).get("properties") or {}):
                    if pk in kor_param:
                        param_cakisma.add((str(p), pk))
    if arac_cakisma or onek_cakisma or param_cakisma:
        raise ValueError(
            f"Kör test çakışması: arac={sorted(arac_cakisma)}, onek={sorted(onek_cakisma)}, param={sorted(param_cakisma)}"
        )
    return {"dosya": len(envanter_yollari), "arac_cakisma": 0, "onek_cakisma": 0, "param_cakisma": 0}


def test_kor_test_sifir_arac_ve_parametre_kesisimi(tmp_path):
    assert len(AILELER) == 6
    assert len(KOR_ARACLAR) == 30
    # Tüm kör test araçları gelecekteki eğitimlere karşı korunan listeye dahil olmalı
    assert KOR_ARAC_ADLARI <= korunan_arac_adlari()

    bilinen_arac = set(TOOLS) | set(HELDOUT) | {f"{x[0]}_{ek}" for x in NIYET_ALANLARI for ek in ("cancel", "list")}
    bilinen_param = set()
    for t in [*TOOLS.values(), *HELDOUT.values()]:
        bilinen_param.update((t["function"]["parameters"].get("properties") or {}).keys())

    aile_onek = tuple(f"{a}_" for a in AILELER)
    kor_param = {
        k for t in KOR_ARACLAR.values()
        for k in (t["function"]["parameters"].get("properties") or {})
    }
    assert not (KOR_ARAC_ADLARI & bilinen_arac)
    assert not any(ad.startswith(aile_onek) for ad in bilinen_arac)
    assert not (kor_param & bilinen_param)

    # #24: Envanter doğrulaması dosya yokken fail-closed olmalı, aile/parametre çakışmasını yakalamalı
    with pytest.raises(FileNotFoundError, match="eksik"):
        kor_test_envanter_ayrimi_dogrula([tmp_path / "yok.jsonl"])

    temiz = tmp_path / "temiz.jsonl"
    temiz.write_text(json.dumps({"tools": [{"type": "function", "function": {
        "name": "todo_add", "parameters": {"type": "object", "properties": {"title": {"type": "string"}}},
    }}]}) + "\n", encoding="utf8")
    assert kor_test_envanter_ayrimi_dogrula([temiz])["dosya"] == 1

    sizan = tmp_path / "sizan.jsonl"
    sizan.write_text(json.dumps({"tools": [{"type": "function", "function": {
        "name": "marina_custom_tool", "parameters": {"type": "object", "properties": {"x": {"type": "string"}}},
    }}]}) + "\n", encoding="utf8")
    with pytest.raises(ValueError, match="onek="):
        kor_test_envanter_ayrimi_dogrula([sizan])


def test_kor_test_600_dagilim_ve_150_insan_cekirdegi():
    plan = kor_test_plan(seed=2026)
    assert len(plan) == 600
    assert len({t["seed_id"] for t in plan}) == 600

    gruplar = Counter(t["hucre"]["ana_grup"] for t in plan)
    assert gruplar == {"CALL": 240, "ASK": 180, "ABSTAIN": 180}

    insan = Counter(t["hucre"]["ana_grup"] for t in plan if t["hucre"]["insan_dogrulama"])
    assert insan == {"CALL": 50, "ASK": 50, "ABSTAIN": 50}

    # Tüm CALL hedefleri kendi şemasına %100 uymalı
    for t in plan:
        if t["hucre"]["ana_grup"] == "CALL":
            semalar = {a["function"]["name"]: a for a in t["araclar"]}
            cagrilar = [c for a in t["iskelet"] for c in a.get("cagrilar", [])]
            assert len(cagrilar) == 1
            c = cagrilar[0]
            assert dogrula({"id": "c1", "type": "function", "function": c}, semalar) is None


def test_kor_repair_100_ve_puanlama():
    kayitlar = kor_repair_plan(seed=2027)
    assert len(kayitlar) == 100
    assert Counter(k["bozma"] for k in kayitlar) == {
        "eksik_alan": 20, "yanlis_tip": 20, "fazla_alan": 20, "yanlis_alan_adi": 20, "yanlis_arac_adi": 20,
    }
    for o in kayitlar:
        n, = karar_noktalari(o)
        puan = puanla(o, n, n["altin"])
        assert puan["davranis_dogru"]
        assert puan["tam_cagri"]


def test_kor_test_uret_kuru_ve_insan_formu(tmp_path):
    tahmin = calistir(hedef_dizin=tmp_path, kuru=True)
    assert tahmin["ana_senaryo"] == 600
    assert tahmin["repair_senaryo"] == 100
    assert tahmin["tahmini_yazar_usd"] > 0

    ornekler = [
        {
            "ornek_id": f"kor1-{i:04d}",
            "hucre": {"ana_grup": g, "alt_tur": "dogrudan", "aile": "marina", "insan_dogrulama": True},
            "mesajlar": [{"role": "user", "content": "Test isteği"}, {"role": "assistant", "content": "Yanıt"}],
        }
        for i, g in enumerate(["CALL", "ASK", "ABSTAIN"])
    ]
    form = tmp_path / "form.md"
    _insan_formu_yaz(ornekler, form)
    metin = form.read_text(encoding="utf8")
    assert "kor1-0000" in metin and "kor1-0002" in metin and "ABSTAIN" in metin


def test_kor_test_cache_kokeni_repair_fallback_ve_kelvin(tmp_path, monkeypatch):
    # #20: farklı yargıç modeli eski önbelleği kendi etiketi gibi kullanmamalı
    yargic_dizin = tmp_path / "judge"
    yargic_dizin.mkdir()
    (yargic_dizin / "s1.json").write_text(
        json.dumps({"_model": "eski/model", "etiketler": {"s1-0": {"etiket": "iyi"}}}),
        encoding="utf8",
    )
    cagrildi = []

    def sahte_chat(payload, key, **kw):
        cagrildi.append(payload["model"])
        return {
            "content": '{"ortak":{"D2":"evet","D3":"evet","D4":"evet","D5":"evet"},"varyant":{"0":{"D1":"evet","D6":"evet"}},"gerekce":""}',
            "cost_usd": 0.002,
        }

    monkeypatch.setattr(kor_test_uret.openrouter, "chat", sahte_chat)
    orn = [{
        "ornek_id": "s1-0", "seed_id": "s1", "sistem": "s", "araclar": [],
        "hucre": {"karar": "sohbet"}, "mesajlar": [{"role": "user", "content": "u"}, {"role": "assistant", "content": "a"}],
    }]
    sec, log = _yargila_grup(orn, "yeni/model", "k", openrouter.ButceTakipci(1.0), yargic_dizin, None)
    assert cagrildi == ["yeni/model"]
    assert sec is not None and len(log) == 1

    # #23: _repair_dogallastir bütçe/API hatasında teknik şablonu sessizce başarılı saymamalı
    def butce_hata(*a, **kw):
        raise openrouter.ButceAsildi("bitti")

    monkeypatch.setattr(kor_test_uret.openrouter, "chat", butce_hata)
    rep = kor_repair_plan(seed=2027)[0]
    ham_rep = tmp_path / "rep"
    ham_rep.mkdir()
    sonuc, _ = _repair_dogallastir(rep, "yazar/m", "k", openrouter.ButceTakipci(1.0), ham_rep, None)
    assert sonuc["dogallastirma_basarili"] is False

    # #25: Kelvin sorusu 273,15 K ve 273.15 K cevaplarını kabul etmeli, 273'ü reddetmeli
    plan = kor_test_plan(seed=2026)
    kelvin_t = next(t for t in plan if "Kelvin" in t["yonerge"]["kullanici"])
    u = ["0 Santigrat derece kaç Kelvin eder?"] * 3
    assert "asistan_sonuc_eksik" not in validate.kontrol(kelvin_t, {"kullanici": u, "son_mesaj": "0 °C, 273,15 K eder."})["genel"]
    assert "asistan_sonuc_eksik" not in validate.kontrol(kelvin_t, {"kullanici": u, "son_mesaj": "273.15 K değerindedir."})["genel"]
    assert "asistan_sonuc_eksik" in validate.kontrol(kelvin_t, {"kullanici": u, "son_mesaj": "Yaklaşık 273 K eder."})["genel"]

    # #22: bildirim altın yanıt yönergesi soru sormamayı istemeli
    bildirim_t = next(t for t in plan if t["hucre"].get("alt_tur") == "bildirim")
    assert "soru sorma" in bildirim_t["yonerge"]["son_mesaj"].lower()

    # #50: kilitli yerel veya Drive hedefi API anahtarı / ücretli çağrı başlamadan reddedilmeli
    kilit_hedef = tmp_path / "kilit_yerel"
    kilit_hedef.mkdir()
    (kilit_hedef / "SHA256SUMS.json").write_text("{}", encoding="utf8")
    anahtar_cagri = []
    monkeypatch.setattr(kor_test_uret.openrouter, "get_key", lambda: anahtar_cagri.append(1) or "k")
    with pytest.raises(FileExistsError, match="üzerine yazılamaz"):
        calistir(hedef_dizin=kilit_hedef, limit=1)
    assert anahtar_cagri == []

    temiz_hedef = tmp_path / "temiz_yerel"
    kilit_drive = tmp_path / "kilit_drive"
    kilit_drive.mkdir()
    (kilit_drive / "kor_test_v1.jsonl").write_text("{}\n", encoding="utf8")
    with pytest.raises(FileExistsError, match="üzerine yazılamaz"):
        calistir(hedef_dizin=temiz_hedef, limit=1, drive_yedek=kilit_drive)
    assert anahtar_cagri == []
