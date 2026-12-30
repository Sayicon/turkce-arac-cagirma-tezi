import json

import pytest

from scripts import birlestir, karisim_denetle


def test_arsivdeki_parcayla_sessizce_birlestirmez(tmp_path, monkeypatch):
    monkeypatch.setattr(birlestir, "ROOT", tmp_path)
    dizin = tmp_path / "runs" / "egitim_01"
    dizin.mkdir(parents=True)
    rapor = dizin / "judge_report.md"
    rapor.write_text("Son veri 12", encoding="utf-8")
    with pytest.raises(FileNotFoundError, match="final.jsonl"):
        birlestir._oku("egitim_*")
    rapor.write_text("ATLANDI (28.10)", encoding="utf-8")
    assert birlestir._oku("egitim_*") == ([], [])


def test_maskeli_hata_ve_hedef_ayri_sayilir():
    sema = {"type": "object", "properties": {"kent": {"type": "string"}}, "required": ["kent"]}
    arac = {"function": {"name": "hava", "parameters": sema}}
    hatali = {"function": {"name": "hava", "arguments": {"sehir": "İzmit"}}}
    mesaj = {"role": "assistant", "tool_calls": [hatali]}
    sonuc = {"role": "tool", "content": {"error": {"code": "unexpected_argument"}}}
    satir = {"kaynak": "test", "tools": [arac],
             "messages": [dict(mesaj, egitim_disi=True), sonuc, mesaj]}
    say = karisim_denetle.tara([json.dumps(satir)])["test"]
    assert say["maskeli"] == say["uyusmazlik_unexpected_argument_missing_argument"] == 1
    assert say["hedef_cagri"] == say["ret"] == say["sema_reddi"] == say["retli_satir"] == 1
