"""C5 için ayrı, tek GPU'lu Colab koşusu. Yalnız doğrulanmış C5 kaydı yüklenir."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import zipfile

VERI = "7ffd61ec3e326ef72b192cc3f93561ac357c08329048d16703fb314e7c1a527f"
TABAN_REV = "c1899de289a04d12100db370d81485cdf75e47ca"
KOK = Path("/content")
PARCA = 12_000_000


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def denetle(p, ad):
    if ad != "adaptor" and not re.fullmatch(r"checkpoint-[1-9][0-9]*", ad):
        raise ValueError(ad)
    gereken = ["adapter_config.json", "adapter_model.safetensors"]
    with zipfile.ZipFile(p) as z:
        if ad != "adaptor":
            gereken += ["optimizer.pt", "scheduler.pt", "rng_state.pth", "scaler.pt"]
            durum = json.loads(z.read("trainer_state.json"))
            if ad != f"checkpoint-{durum['global_step']}" or not 0 < durum["global_step"] <= durum["max_steps"]:
                raise ValueError("Adım tutarsız")
        else:
            gereken += ["tokenizer.json"]
        if any(z.getinfo(k).file_size == 0 for k in gereken) or z.testzip():
            raise ValueError("Bozuk kayıt")


def yayinla(dizin):
    ad = dizin.name
    p = KOK / (ad + ".zip")
    with zipfile.ZipFile(p, "w") as z:
        for f in sorted(dizin.iterdir()):
            if f.is_file():
                z.write(f, f.name)
    denetle(p, ad)
    with p.open("rb") as f:
        i = 0
        while parca := f.read(PARCA):
            (KOK / f"{ad}.{i:03}.bin").write_bytes(parca)
            i += 1
    kayit = dict(ad=ad, sha=sha(p), parca=i, veri=VERI, kod=sha(Path(__file__).with_name("egitim.py")))
    p.unlink()
    tmp = KOK / "c5-son.tmp"
    tmp.write_text(json.dumps(kayit), encoding="utf8")
    tmp.replace(KOK / "c5-son.json")
    print("C5_KAYIT", ad, flush=True)


def devam_cifti(alan):
    zip_var = (alan / "devam.zip").is_file()
    if zip_var != (alan / "devam.json").is_file():
        raise ValueError("Eksik devam paketi")
    return zip_var


def main():
    devam = devam_cifti(Path.cwd())
    from c3 import TABAN, dogrula
    import torch
    from huggingface_hub import snapshot_download
    if torch.cuda.device_count() != 1 or os.environ["C5_GPU"] not in torch.cuda.get_device_name():
        raise RuntimeError("GPU eşleşmedi")
    veri = Path("aday.jsonl")
    dogrula(veri, VERI)
    cikti = Path("c5_sft")
    cikti.mkdir()
    if devam:
        kayit = json.loads(Path("devam.json").read_text())
        if kayit["veri"] != VERI or kayit["kod"] != sha(Path("egitim.py")):
            raise ValueError("Farklı deney")
        ad = kayit["ad"]
        if ad == "adaptor":
            raise ValueError("Tamamlanmış deney")
        dogrula(Path("devam.zip"), kayit["sha"])
        denetle(Path("devam.zip"), ad)
        with zipfile.ZipFile("devam.zip") as z:
            z.extractall(cikti / ad)
    # scripts/egitim.py --c4-arsiv bayrağı C4 doğrulama özetini korumak için değişmeden kullanılır;
    # uzak çalışma dizinindeki bu tek satırlık bağlayıcı yayinla çağrısını c5.yayinla'ya yönlendirir.
    Path("c4.py").write_text("from c5 import yayinla\n", encoding="utf8")
    model = Path(snapshot_download("Qwen/Qwen3-0.6B", revision=TABAN_REV,
                 allow_patterns=[*TABAN, "generation_config.json", "vocab.json", "merges.txt"]))
    for ad, beklenen in TABAN.items():
        dogrula(model / ad, beklenen)
    print("C5 doğrulandı", torch.cuda.get_device_name(), torch.__version__, VERI, flush=True)
    subprocess.run([sys.executable, "-u", "egitim.py", "--model", str(model),
                    "--veri", str(veri), "--cikti", str(cikti), "--azami-uzunluk", "6144",
                    "--yigin", "1", "--biriktir", "16", "--seed", "0", "--c4-arsiv"], check=True)


if __name__ == "__main__":
    main()
