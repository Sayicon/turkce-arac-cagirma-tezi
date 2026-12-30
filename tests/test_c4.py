import json
import shutil
import zipfile

import pytest

from colab import c4, c4_yonet as y


@pytest.fixture
def ortam(tmp_path, monkeypatch):
    yerel, drive, uzak = (tmp_path / x for x in ("yerel", "drive", "uzak"))
    for dizin in (yerel, drive, uzak):
        dizin.mkdir()
    monkeypatch.setattr(c4, "KOK", uzak)
    monkeypatch.setattr(c4, "PARCA", 240)
    monkeypatch.setattr(c4, "__file__", str(uzak / "c4.py"))
    monkeypatch.setattr(y, "ALAN", yerel)
    monkeypatch.setattr(y, "DRIVE", drive)
    shutil.copyfile(y.EGITIM, uzak / "egitim.py")
    veri = tmp_path / "aday.jsonl"
    veri.write_bytes(b"{}\n")
    monkeypatch.setattr(y, "VERI_YOLU", veri)
    monkeypatch.setattr(y, "VERI", c4.sha(veri))
    monkeypatch.setattr(c4, "VERI", c4.sha(veri))

    def aktar(ad, f, yukle):
        assert not yukle
        shutil.copyfile(uzak / f.name, f)

    monkeypatch.setattr(y, "aktar", aktar)
    return uzak


def kayit(uzak, adim):
    p = uzak / f"checkpoint-{adim}"
    p.mkdir()
    for ad in ("adapter_model.safetensors", "adapter_config.json", "optimizer.pt",
               "scheduler.pt", "rng_state.pth", "scaler.pt"):
        (p / ad).write_bytes(b"x")
    (p / "trainer_state.json").write_text(json.dumps(dict(global_step=adim, max_steps=3802)))
    return p


def test_c4_aktar_ve_devam_et(ortam, tmp_path):
    for adim in (10, 100):
        p = kayit(ortam, adim)
        c4.yayinla(p)
        assert y.indir("test", tmp_path) == p.name
        assert (y.DRIVE / (p.name + ".zip")).read_bytes() == (y.ALAN / (p.name + ".zip")).read_bytes()
    assert y.son_kayit().stem == "checkpoint-100"
    paket = tmp_path / "paket.zip"
    y.paketle(paket)
    with zipfile.ZipFile(paket) as z:
        assert json.loads(z.read("devam.json"))["ad"] == "checkpoint-100"
        assert z.read("devam.zip") == (y.ALAN / "checkpoint-100.zip").read_bytes()
    (y.ALAN / "checkpoint-100.zip").write_bytes(b"bozuk")
    with pytest.raises(ValueError, match="özeti"):
        y.paketle(tmp_path / "deneme.zip")


def test_c4_yarim_kayit_yayinlanmaz(ortam):
    p = kayit(ortam, 10)
    (p / "optimizer.pt").write_bytes(b"")
    with pytest.raises(ValueError):
        c4.yayinla(p)
    assert not (ortam / "c4-son.json").exists()


def test_c4_yanlis_deney_ve_biten_kosu(ortam, tmp_path):
    with pytest.raises(ValueError):
        y.dogrula({"veri": "c3"})
    p = ortam / "adaptor"
    p.mkdir()
    for ad in ("adapter_config.json", "adapter_model.safetensors", "tokenizer.json"):
        (p / ad).write_bytes(b"x")
    c4.yayinla(p)
    assert y.indir("test", tmp_path) == "adaptor"
    (y.DRIVE / "adaptor.zip").unlink()
    y.esitle()
    assert c4.sha(y.DRIVE / "adaptor.zip") == c4.sha(y.ALAN / "adaptor.zip")
    with pytest.raises(RuntimeError, match="zaten"):
        y.son_kayit()


@pytest.mark.parametrize("uzanti", ["json", "zip"])
def test_yarim_devam_egitime_baslamaz(ortam, uzanti):
    (ortam / ("devam." + uzanti)).touch()
    with pytest.raises(ValueError, match="Eksik"):
        c4.devam_cifti(ortam)
    (y.ALAN / ("checkpoint-10." + uzanti)).touch()
    with pytest.raises(ValueError, match="Eksik"):
        y.son_kayit()


@pytest.mark.parametrize("hata", [zipfile.BadZipFile(), KeyError()])
def test_ara_aktarim_hatasi_son_adaptoru_engellemez(ortam, monkeypatch, hata):
    from unittest.mock import MagicMock
    from pathlib import Path
    import subprocess
    monkeypatch.setattr(y, "kontrol", lambda ad: "T4")
    monkeypatch.setattr(y, "cli", lambda *a, **kw: "")
    monkeypatch.setattr(y, "gonder", lambda *a: Path("test.py"))
    (ortam / "c4-000.bin").write_bytes(b"x")
    (y.ALAN / "c4-000.bin").write_bytes(b"x")
    islem = MagicMock()
    islem.stdout = ["C4_KAYIT checkpoint-10", "C4_KAYIT adaptor", "C4_TAMAM"]
    islem.wait.return_value = 0
    m = MagicMock()
    m.return_value.__enter__.return_value = islem
    monkeypatch.setattr(subprocess, "Popen", m)
    indir = MagicMock(side_effect=[hata, "adaptor"])
    monkeypatch.setattr(y, "indir", indir)
    assert y.calistir("test", y.ALAN)
    assert indir.call_count == 2


def test_c4_tahsis_sirasi(monkeypatch):
    from types import SimpleNamespace
    saat = [0]
    secimler = []

    def yeni(cmd, **kw):
        gpu = cmd[-1]
        secimler.append((saat[0], gpu))
        saat[0] += 4
        return SimpleNamespace(stdout="503", stderr="")

    def cli(*args):
        if secimler and secimler[-1][1] == "T4":
            return "[tez-c4-t4] Hardware: T4 |"
        return "No active sessions found"

    monkeypatch.setattr(y, "time", SimpleNamespace(monotonic=lambda: saat[0],
                       sleep=lambda s: saat.__setitem__(0, saat[0] + s)))
    monkeypatch.setattr(y.subprocess, "run", yeni)
    monkeypatch.setattr(y, "cli", cli)
    assert y.tahsis() == "tez-c4-t4"
    assert {gpu: min(t for t, ad in secimler if ad == gpu) for gpu in ("A100", "L4", "T4")} == {
        "A100": 0, "L4": 240, "T4": 600}
