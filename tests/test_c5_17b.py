import json
import shutil
import zipfile
from types import SimpleNamespace

import pytest

from colab import c5_17b, c5_17b_yonet as y
from scripts.egitim_17b import _duman_altkume, gpu_ayari, hassasiyet_sec


@pytest.fixture
def ortam(tmp_path, monkeypatch):
    yerel, drive, uzak = (tmp_path / x for x in ("yerel", "drive", "uzak"))
    for dizin in (yerel, drive, uzak):
        dizin.mkdir()
    monkeypatch.setattr(c5_17b, "KOK", uzak)
    monkeypatch.setattr(c5_17b, "PARCA", 240)
    monkeypatch.setattr(c5_17b, "__file__", str(uzak / "c5_17b.py"))
    monkeypatch.setattr(y, "ALAN", yerel)
    monkeypatch.setattr(y, "DRIVE", drive)
    shutil.copyfile(y.EGITIM, uzak / "egitim_17b.py")
    veri = tmp_path / "aday.jsonl"
    veri.write_bytes(b"{}\n")
    monkeypatch.setattr(y, "VERI_YOLU", veri)
    monkeypatch.setattr(y, "VERI", c5_17b.sha(veri))
    monkeypatch.setattr(c5_17b, "VERI", c5_17b.sha(veri))

    def aktar(ad, f, yukle):
        assert not yukle
        shutil.copyfile(uzak / f.name, f)

    monkeypatch.setattr(y, "aktar", aktar)
    return uzak


def kayit(uzak, adim, *, fp16=False):
    p = uzak / f"checkpoint-{adim}"
    p.mkdir()
    dosyalar = ["adapter_model.safetensors", "adapter_config.json", "optimizer.pt",
                "scheduler.pt", "rng_state.pth"]
    if fp16:
        dosyalar.append("scaler.pt")
    for ad in dosyalar:
        (p / ad).write_bytes(b"x")
    (p / "trainer_state.json").write_text(json.dumps(dict(global_step=adim, max_steps=3808)))
    return p


def test_hassasiyet_sec_t4_ve_ampere():
    assert hassasiyet_sec("oto", major=7, bf16_destekli=True) == ("fp16", False)
    assert hassasiyet_sec("oto", major=8, bf16_destekli=True) == ("bf16", True)
    assert hassasiyet_sec("bf16", major=7, bf16_destekli=True) == ("bf16", False)


def test_gpu_ayari_etkin_yigin_16():
    for ad, beklenen_h in (("NVIDIA A100-SXM4-40GB", "bf16"), ("NVIDIA L4", "bf16"), ("Tesla T4", "fp16")):
        ayar = gpu_ayari(ad)
        assert ayar["yigin"] * ayar["biriktir"] == 16
        assert ayar["hassasiyet"] == beklenen_h


def test_duman_altkume_en_uzunlari_basa_alir():
    veri = [{"input_ids": [1] * (i + 1), "labels": [-100] * (i + 1)} for i in range(60)]
    alt = _duman_altkume(veri, yigin=2, biriktir=8, adim=2)
    assert len(alt) == 32
    assert [len(x["input_ids"]) for x in alt[:16]] == list(range(60, 44, -1))


def test_c5_17b_bf16_scaler_olmadan_aktar_ve_devam(ortam, tmp_path):
    p = kayit(ortam, 100, fp16=False)
    c5_17b.yayinla(p, hassasiyet="bf16")
    assert y.indir("test", tmp_path) == "checkpoint-100"
    assert (y.DRIVE / "checkpoint-100.zip").read_bytes() == (y.ALAN / "checkpoint-100.zip").read_bytes()
    paket = tmp_path / "paket.zip"
    y.paketle(paket)
    with zipfile.ZipFile(paket) as z:
        assert "c5_17b.py" in z.namelist()
        assert "egitim_17b.py" in z.namelist()
        bilgi = json.loads(z.read("devam.json"))
        assert bilgi["ad"] == "checkpoint-100"
        assert bilgi["hassasiyet"] == "bf16"


def test_c5_17b_fp16_scaler_eksikse_reddeder(ortam):
    p = kayit(ortam, 10, fp16=False)
    with pytest.raises(KeyError):
        c5_17b.yayinla(p, hassasiyet="fp16")


def test_c5_17b_esitle_yerel_ozet_dogrular(ortam, tmp_path):
    p = ortam / "adaptor"
    p.mkdir()
    for ad in ("adapter_config.json", "adapter_model.safetensors", "tokenizer.json"):
        (p / ad).write_bytes(b"x")
    c5_17b.yayinla(p, hassasiyet="bf16")
    assert y.indir("test", tmp_path) == "adaptor"
    (y.DRIVE / "adaptor.zip").unlink()
    (y.ALAN / "adaptor.zip").write_bytes(b"bozuk")
    with pytest.raises(ValueError, match="Yerel adaptör özeti farklı"):
        y.esitle()


def test_c5_17b_tahsis_varsayilan_t4_denemez(monkeypatch):
    saat = [0]
    secimler = []

    def yeni(cmd, **kw):
        secimler.append((saat[0], cmd[-1]))
        saat[0] += 10
        return SimpleNamespace(stdout="503", stderr="")

    monkeypatch.setattr(y, "time", SimpleNamespace(monotonic=lambda: saat[0],
                        sleep=lambda s: saat.__setitem__(0, saat[0] + s)))
    monkeypatch.setattr(y.subprocess, "run", yeni)
    monkeypatch.setattr(y, "cli", lambda *a: "No active sessions found")
    with pytest.raises(RuntimeError, match="A100/H100/L4"):
        y.tahsis(t4_izin=False)
    assert {g for _, g in secimler} == {"A100", "L4"}


def test_c5_17b_devam_hassasiyet_uyumsuzlugu_reddedilir(ortam, tmp_path, monkeypatch):
    # #29: bf16 devam paketi fp16 hedef GPU ile uyuşmazsa başlatmadan reddedilmeli
    with pytest.raises(ValueError, match="uyumsuz"):
        c5_17b.devam_hassasiyet_dogrula("bf16", "fp16")
    c5_17b.devam_hassasiyet_dogrula("fp16", "fp16")

    # #51: calistir içindeki hassasiyet uyumsuzluğunda kendisi açtığı oturumu kapatmalı, kullanıcı oturumuna dokunmamalı
    girdi = tmp_path / "girdi.zip"
    with zipfile.ZipFile(girdi, "w") as z:
        z.writestr("devam.json", json.dumps({"ad": "checkpoint-10", "hassasiyet": "bf16"}))
    stop_cagri = []

    def sahte_cli(*a, **kw):
        if a[0] == "sessions":
            return "[tez-c5-17b-t4] Hardware: T4 " if not stop_cagri else "No active sessions found"
        if a[0] == "usage":
            return "ok"
        if a[0] == "stop":
            stop_cagri.append(a)
            return "stopped"
        raise AssertionError(f"Beklenmeyen çağrı: {a}")

    monkeypatch.setattr(y, "cli", sahte_cli)
    with pytest.raises(ValueError, match="uyumsuz"):
        y.calistir("tez-c5-17b-t4", tmp_path, kendisi_acti=True)
    assert len(stop_cagri) == 1

    stop_cagri.clear()
    with pytest.raises(ValueError, match="uyumsuz"):
        y.calistir("tez-c5-17b-t4", tmp_path, kendisi_acti=False)
    assert len(stop_cagri) == 0


def test_c5_17b_duman_kurulum_hatasi_sahiplik_ve_stop_dogrulama(tmp_path, monkeypatch):
    # #30: kendisi açtığı oturum kurulum hatasında kapatılır, kullanıcı oturumu kapatılmaz
    dur_cagri = []

    def sahte_cli(*a, **kw):
        if a[0] == "sessions":
            return "[tez-c5-17b-a100] Hardware: A100 " if not dur_cagri else "No active sessions found"
        if a[0] == "usage":
            return "usage ok"
        if a[0] == "install":
            raise RuntimeError("install fail")
        if a[0] == "stop":
            dur_cagri.append(a)
            return "stopped"
        return ""

    monkeypatch.setattr(y, "cli", sahte_cli)
    with pytest.raises(RuntimeError, match="install fail"):
        y.calistir("tez-c5-17b-a100", tmp_path, duman=True, kendisi_acti=True)
    assert len(dur_cagri) == 1

    dur_cagri.clear()
    with pytest.raises(RuntimeError, match="install fail"):
        y.calistir("tez-c5-17b-a100", tmp_path, duman=True, kendisi_acti=False)
    assert len(dur_cagri) == 0


def test_c5_17b_stop_hatasi_basari_bildirmez_ve_son_kaydi_kurtarir(tmp_path, monkeypatch):
    # #34: stop başarısız ve oturum hâlâ açıksa başarı dönmemeli
    def cli_acik(*a, **kw):
        if a[0] == "stop":
            raise RuntimeError("stop timeout")
        if a[0] == "sessions":
            return "[tez-c5-17b-t4] Hardware: T4 "
        return ""

    monkeypatch.setattr(y, "cli", cli_acik)
    kapandi, sebep = y._durdur_ve_dogrula("tez-c5-17b-t4")
    assert kapandi is False
    assert "stop timeout" in sebep

    # #35: yayınlanmış son kayıt ilk indirmede başarısız olursa oturum kapatılmadan kurtarma denenmeli
    (tmp_path / "girdi.zip").write_bytes(b"PK\x05\x06" + b"\x00" * 18)
    (tmp_path / "c5-17b-000.bin").write_bytes(b"abc")
    stop_say = []
    indir_deneme = [0]

    def sahte_cli(*a, **kw):
        if a[0] == "sessions":
            return "[tez-c5-17b-t4] Hardware: T4 " if not stop_say else "No active sessions found"
        if a[0] == "usage":
            return "ok"
        if a[0] == "install":
            return "ok"
        if a[0] == "stop":
            stop_say.append(a)
            return "stopped"
        return ""

    class SahtePopen:
        def __init__(self, *a, **kw):
            self.stdout = ["C5_17B_KAYIT adaptor\n"]
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def wait(self):
            return 1

    def sahte_gonder(ad, p, gpu, **kw):
        (tmp_path / "c5-17b-000.bin").write_bytes(b"abc")
        return tmp_path / "calistir.py"

    def sahte_aktar(ad, f, yukle):
        f.write_bytes(b"abc")

    def sahte_indir(ad, dizin):
        indir_deneme[0] += 1
        raise RuntimeError("gecici ag hatasi")

    monkeypatch.setattr(y, "cli", sahte_cli)
    monkeypatch.setattr(y, "gonder", sahte_gonder)
    monkeypatch.setattr(y, "aktar", sahte_aktar)
    monkeypatch.setattr(y, "indir", sahte_indir)
    monkeypatch.setattr(y.subprocess, "Popen", SahtePopen)
    monkeypatch.setattr(y.time, "sleep", lambda s: None)

    with pytest.raises(RuntimeError, match="kurtarılamadı"):
        y.calistir("tez-c5-17b-t4", tmp_path, kendisi_acti=True)
    # 1 satır içi deneme + 2 kurtarma denemesi, kurtarılamadığı için stop çağrılmadı
    assert indir_deneme[0] == 3
    assert len(stop_say) == 0
