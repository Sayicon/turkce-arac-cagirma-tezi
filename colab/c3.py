"""Tek başına çalışır. Varsayılan yalnız paket kontrolü. GPU için ayrı kip gerekir."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

PAKET = "a13a6e3d63e1dc35df080e0cf2a643e3b121685c4e96eb8bf3a33f45d85449bf"
TABAN = {
    "model.safetensors": "f47f71177f32bcd101b7573ec9171e6a57f4f4d31148d38e382306f42996874b",
    "config.json": "660db3b73d788119c04535e48cf9be5f55bc3100841a718637ae695b442f27dd",
    "tokenizer.json": "aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4",
    "tokenizer_config.json": "d5d09f07b48c3086c508b30d1c9114bd1189145b74e982a265350c923acd8101",
}
VERI = "data/bulk/karisim_c3_sft.jsonl"
KAYIT = "checkpoints/06b_c3_sft/checkpoint-400"


def dogrula(yol, beklenen):
    with yol.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != beklenen:
            raise ValueError(f"SHA-256 uyuşmuyor: {yol}")


def hazirla(kaynak, alan):
    paket = alan / "c3.zip"
    shutil.copyfile(kaynak, paket)
    dogrula(paket, PAKET)
    with zipfile.ZipFile(paket) as z:
        dosyalar = json.loads(z.read("SHA256.json"))
        for ad, sha in dosyalar.items():
            yol = alan / ad
            if not yol.resolve().is_relative_to(alan.resolve()):
                raise ValueError(ad)
            z.extract(ad, alan)
            dogrula(yol, sha)
    durum = json.loads((alan / KAYIT / "trainer_state.json").read_text(encoding="utf-8"))
    with (alan / VERI).open(encoding="utf-8") as f:
        sayi = sum(1 for _ in f)
    if (sayi, durum["global_step"], durum["max_steps"]) != (61598, 400, 3848):
        raise ValueError("Paket beklenen deneyle uyuşmuyor.")
    print("Paket doğrulandı. 61.598 satır, kayıt 400/3848.", flush=True)
    return dosyalar


def devam_hazirla(cikti, alan, dosyalar):
    """Yalnız boş bir dizini başlat. Var olan kaydın üzerine yazma."""
    cikti.mkdir(parents=True, exist_ok=True)
    if not any(cikti.iterdir()):
        shutil.copytree(alan / KAYIT, cikti / "checkpoint-400")
    kayitlar = []
    for yol in cikti.iterdir():
        if yol.name == "adaptor":
            raise RuntimeError("Bu koşunun adaptör klasörü var. Önce sonucu incele.")
        adim = yol.name.removeprefix("checkpoint-")
        if not (yol.name.startswith("checkpoint-") and adim.isdecimal() and yol.is_dir()):
            raise RuntimeError(f"Tanınmayan koşu içeriği: {yol}")
        kayitlar.append(yol)
    if not kayitlar:
        raise RuntimeError(f"Devam kaydı bulunamadı: {cikti}")
    son = max(kayitlar, key=lambda x: int(x.name.split("-")[-1]))
    for ad in ("trainer_state.json", "optimizer.pt", "adapter_model.safetensors",
               "rng_state.pth", "scheduler.pt", "scaler.pt", "adapter_config.json"):
        dosya = son / ad
        if not dosya.is_file() or dosya.stat().st_size == 0:
            raise RuntimeError(f"Eksik kayıt: {dosya}")
    durum = json.loads((son / "trainer_state.json").read_text(encoding="utf-8"))
    if son.name != f"checkpoint-{durum['global_step']}" or durum["max_steps"] != 3848:
        raise ValueError("Devam kaydı tutarsız")
    if son.name == "checkpoint-400":
        for ad, sha in dosyalar.items():
            if ad.startswith(KAYIT + "/"):
                dogrula(son / Path(ad).name, sha)


def sinirli_deneme(betik):
    """Yalnız geçici açılmış kopyaya erken durdurma ekle. LR planını değiştirme."""
    kaynak = betik.read_text(encoding="utf8")
    satir = "        def on_step_end(self, args, state, control, **kw):"
    if kaynak.count(satir) != 1:
        raise ValueError("Durdurma noktası bulunamadı")
    ek = """
        def on_train_begin(self, args, state, control, **kw):
            if (state.global_step, state.max_steps) != (400, 3848):
                raise RuntimeError("Beklenen kayıt yüklenmedi")
            print("Başlangıç", state.global_step, state.max_steps, kw["optimizer"].param_groups[0]["lr"], flush=True)
            torch.cuda.reset_peak_memory_stats()
"""
    dur = """
            print("Deneme", state.global_step, kw["optimizer"].param_groups[0]["lr"],
                  torch.cuda.max_memory_allocated() / 2**30, flush=True)
            control.should_log = True
            if state.global_step >= 402:
                control.should_training_stop = True
"""
    betik.write_text(kaynak.replace(satir, ek + satir + dur), encoding="utf8")


def main():
    kip = os.environ.get("TEZ_KIP", "kontrol")
    if kip not in {"kontrol", "duman", "donus402", "kesif400"}:
        raise ValueError(kip)
    varsayilan = "G:/Drive'ım" if os.name == "nt" else "/content/drive/MyDrive"
    drive = Path(os.environ.get("TEZ_DRIVE", varsayilan)) / "Bitirme Projesi/colab"
    with tempfile.TemporaryDirectory(prefix="tez-c3-") as dizin:
        alan = Path(dizin)
        # Geçici deneme için arşivi doğrudan Colab'a yüklemek yeterli.
        gecici = kip in {"kontrol", "duman", "donus402"} and os.environ.get("TEZ_GECICI") == "1"
        paket = Path("/content/c3-step400.zip") if gecici else drive / "c3-step400.zip"
        dosyalar = hazirla(paket, alan)
        if kip == "kontrol":
            return
        if not gecici and (not Path("/content/drive/MyDrive").is_dir() or not drive.is_dir()):
            raise RuntimeError("GPU kipleri yalnız Drive bağlı Colab oturumunda çalışır.")
        cikti = drive / "kosular" / kip
        if kip == "kesif400":
            devam_hazirla(cikti, alan, dosyalar)
        if kip == "donus402":
            cikti = alan / "donus402"
            devam_hazirla(cikti, alan, dosyalar)
            sinirli_deneme(alan / "scripts/egitim.py")
        import torch
        from huggingface_hub import snapshot_download

        if not torch.cuda.is_available() or torch.cuda.device_count() != 1:
            raise RuntimeError("Tek GPU bekleniyor.")
        model = Path(snapshot_download("Qwen/Qwen3-0.6B", allow_patterns=[
            *TABAN, "generation_config.json", "vocab.json", "merges.txt"]))
        for ad, sha in TABAN.items():
            dogrula(model / ad, sha)
        veri = alan / VERI
        ek = []
        if kip == "duman":
            # Tekrar denemeler önceki duman kayıtlarından devam etmez.
            cikti = alan / "duman"
            kisa = alan / "duman.jsonl"
            with veri.open(encoding="utf-8") as f, kisa.open("w", encoding="utf-8") as out:
                for i, satir in enumerate(f):
                    if i == 128:
                        break
                    out.write(satir)
            veri = kisa
            ek = ["--azami-adim", "2", "--kayit-adim", "2"]
        komut = [sys.executable, "-u", str(alan / "scripts/egitim.py"), "--model", str(model),
                 "--veri", str(veri), "--cikti", str(cikti), "--azami-uzunluk", "6144",
                 "--yigin", "1", "--biriktir", "16", "--seed", "0", *ek]
        print(torch.__version__, torch.cuda.get_device_name(), komut, flush=True)
        subprocess.run(komut, check=True, timeout=900 if kip == "donus402" else None)


if __name__ == "__main__":
    main()
