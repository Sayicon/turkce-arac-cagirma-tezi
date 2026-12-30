import hashlib
import json

import pytest

from colab.c3 import KAYIT, devam_hazirla
from scripts.karisim_denetle import tara
from scripts.karisim_adayi import ayir
from scripts.yeniden_puanla import yeniden


@pytest.mark.parametrize("sonuc", ["{", "null", "{}", '{"error":null}'])
def test_aday_onarim_bozuksa_atla(sonuc):
    o = json.loads(satir("{", True, sonuc))
    o["messages"][0]["tool_calls"][0]["id"] = "a"
    o["messages"][1]["tool_call_id"] = "a"
    assert ayir(o) == "ret_bozuk_onarim"


def test_bos_aday_basari_sayilmaz(tmp_path):
    from scripts.karisim_adayi import uret
    yol = tmp_path / "girdi.jsonl"
    yol.write_text(json.dumps(json.loads(satir("{")) | {"id": "bozuk"}), encoding="utf8")
    with pytest.raises(ValueError, match="Boş"):
        uret(yol, tmp_path / "aday")
    assert not (tmp_path / "aday/ozet.json").exists()


def test_ham_gunluk_yoksa_basari_yok(tmp_path, monkeypatch):
    from scripts.yeniden_puanla import main
    monkeypatch.chdir(tmp_path)
    (tmp_path / "runs/taban").mkdir(parents=True)
    (tmp_path / "runs/taban/eski.md").touch()
    monkeypatch.setattr("sys.argv", ["yeniden_puanla", "sonuc"])
    with pytest.raises(SystemExit, match="eski.md"):
        main()


def test_yeniden_puanlama_ham_cevabi_korur():
    o = {"ornek_id": "a", "hucre": {"karar": "sohbet"}, "sistem": "",
         "mesajlar": [{"role": "user"}, {"role": "assistant"}]}
    p = {"ornek_id": "a", "j": 1, "altin": "metin", "davranis_dogru": True, "cevap": {"content": ""}}
    yeni, = yeniden([json.dumps(o)], [json.dumps(p)])
    assert yeni["eski_dogru"] and not yeni["davranis_dogru"] and yeni["cevap"] == p["cevap"]
    with pytest.raises(ValueError, match="Eksik karar"):
        list(yeniden([json.dumps(o)], []))


def test_adayda_hata_hedef_ayrimi():
    o = json.loads(satir("{", True, '{"error":{"code":"missing_argument"}}'))
    c = o["messages"][0]["tool_calls"][0]
    c["id"] = "a"
    assert ayir(o) == "ret_baglanti"
    o["messages"][1]["tool_call_id"] = "a"
    assert ayir(o) == "onarim_guncel"
    assert c["function"]["arguments"] == "{"
    assert json.loads(o["messages"][1]["content"])["error"]["code"] == "invalid_json"
    assert ayir(o) == "ayni"
    assert ayir(json.loads(satir("{"))) == "ret_invalid_json"


def test_kisa_donus_siniri(tmp_path):
    from colab.c3 import sinirli_deneme
    betik = tmp_path / "egitim.py"
    betik.write_text("def main():\n    class Hiz:\n        def on_step_end(self, args, state, control, **kw):\n            pass\n")
    sinirli_deneme(betik)
    kaynak = betik.read_text(encoding="utf8")
    compile(kaynak, str(betik), "exec")
    assert "state.global_step >= 402" in kaynak and "control.should_training_stop = True" in kaynak


def satir(alan="{}", maskeli=False, sonuc=None):
    arac = {"function": {"name": "ara", "parameters": {"type": "object"}}}
    cagri = {"function": {"name": "ara", "arguments": alan}}
    mesajlar = [{"role": "assistant", "egitim_disi": maskeli, "tool_calls": [cagri]}]
    if sonuc is not None:
        mesajlar.append({"role": "tool", "content": sonuc})
    return json.dumps({"kaynak": "test", "tools": [arac], "messages": mesajlar})


def test_bozuk_arguman_sonraki_hedefi_engellemez():
    assert tara([satir("{"), satir()])["test"] == {
        "satir": 2, "hedef_cagri": 2, "ret": 1, "invalid_json": 1,
        "retli_satir": 1, "sema_degerlendirilemedi": 1,
    }


@pytest.mark.parametrize("sonuc,kod", [(None, "eksik_onarim_sonucu"), ("{", "bozuk_onarim_sonucu")])
def test_maskeli_sonuc_sayilir(sonuc, kod):
    assert tara([satir("{", True, sonuc), satir()])["test"] == {
        "satir": 2, "maskeli": 1, kod: 1, "hedef_cagri": 1,
    }


def test_saglam_onarim():
    assert tara([satir("{", True, {"error": {"code": "invalid_json"}}), satir()])["test"] == {
        "satir": 2, "maskeli": 1, "hedef_cagri": 1,
    }


def test_bos_cikti_ve_tekrar(tmp_path):
    kaynak = tmp_path / KAYIT
    kaynak.mkdir(parents=True)
    for ad in ("optimizer.pt", "adapter_model.safetensors", "rng_state.pth",
               "scheduler.pt", "scaler.pt", "adapter_config.json"):
        (kaynak / ad).write_bytes(b"test")
    (kaynak / "trainer_state.json").write_text('{"global_step":400,"max_steps":3848}')
    sha = {KAYIT + "/" + f.name: hashlib.sha256(f.read_bytes()).hexdigest()
           for f in kaynak.iterdir()}
    cikti = tmp_path / "kesif400"
    cikti.mkdir()
    devam_hazirla(cikti, tmp_path, sha)
    devam_hazirla(cikti, tmp_path, sha)
    dosya = cikti / "checkpoint-400" / "optimizer.pt"
    dosya.write_bytes(b"bozuk")
    with pytest.raises(ValueError, match="SHA-256"):
        devam_hazirla(cikti, tmp_path, sha)
    assert dosya.read_bytes() == b"bozuk"


@pytest.mark.parametrize("ad", ["checkpoint-400", "checkpoint-yarim", "bilinmeyen"])
def test_yarim_kayda_dokunma(tmp_path, ad):
    cikti = tmp_path / "kesif400"
    (cikti / ad).mkdir(parents=True)
    with pytest.raises(RuntimeError, match="Eksik kayıt|Tanınmayan"):
        devam_hazirla(cikti, tmp_path, {})
    assert list(cikti.rglob("*")) == [cikti / ad]
