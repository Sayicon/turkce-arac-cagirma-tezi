"""C5 1,7B için ayrı, tek GPU'lu Colab koşusu. Yalnız doğrulanmış Qwen3-1.7B ve C5 kaydı yüklenir."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import zipfile

VERI = "7ffd61ec3e326ef72b192cc3f93561ac357c08329048d16703fb314e7c1a527f"
MODEL_ID = "Qwen/Qwen3-1.7B"
TABAN_REV = "70d244cc86ccca08cf5af4e1e306ecf908b1ad5e"
TABAN_17B = {
    "model-00001-of-00002.safetensors": "169ad53ec313c3a34b06c0809216e4fc072cce444a5d4ff2b59690d064130ed5",
    "model-00002-of-00002.safetensors": "912becff8d60672aa8628ef08c05898d9adf17c2ad4ae3caf99b065622fdeff9",
    "model.safetensors.index.json": "0d660e94b165eb912669a5249dff44b83188c4777a07ddb9611fb78d91b0578d",
    "config.json": "1ddb5b89ebc90dcb417a45c213d818577e65976454d29385c8f6140771d95197",
    "tokenizer.json": "aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4",
    "tokenizer_config.json": "d5d09f07b48c3086c508b30d1c9114bd1189145b74e982a265350c923acd8101",
}
KOK = Path("/content")
PARCA = 12_000_000


def sha(p: Path) -> str:
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def dogrula_dosya(yol: Path, beklenen: str):
    if sha(yol) != beklenen:
        raise ValueError(f"SHA-256 uyuşmuyor: {yol}")


def denetle(p: Path, ad: str, hassasiyet: str | None = None):
    if ad != "adaptor" and not re.fullmatch(r"checkpoint-[1-9][0-9]*", ad):
        raise ValueError(ad)
    gereken = ["adapter_config.json", "adapter_model.safetensors"]
    with zipfile.ZipFile(p) as z:
        if ad != "adaptor":
            gereken += ["optimizer.pt", "scheduler.pt", "rng_state.pth"]
            if hassasiyet == "fp16":
                gereken.append("scaler.pt")
            durum = json.loads(z.read("trainer_state.json"))
            if ad != f"checkpoint-{durum['global_step']}" or not 0 < durum["global_step"] <= durum["max_steps"]:
                raise ValueError("Adım tutarsız")
        else:
            gereken += ["tokenizer.json"]
        if any(z.getinfo(k).file_size == 0 for k in gereken) or z.testzip():
            raise ValueError("Bozuk kayıt")


def yayinla(dizin: Path, hassasiyet: str = "bf16"):
    ad = dizin.name
    p = KOK / (ad + ".zip")
    with zipfile.ZipFile(p, "w") as z:
        for f in sorted(dizin.iterdir()):
            if f.is_file():
                z.write(f, f.name)
    denetle(p, ad, hassasiyet=hassasiyet)
    with p.open("rb") as f:
        i = 0
        while parca := f.read(PARCA):
            (KOK / f"{ad}.{i:03}.bin").write_bytes(parca)
            i += 1
    kayit = dict(
        ad=ad, sha=sha(p), parca=i, veri=VERI,
        kod=sha(Path(__file__).with_name("egitim_17b.py")),
        model=MODEL_ID, rev=TABAN_REV, hassasiyet=hassasiyet,
    )
    p.unlink()
    tmp = KOK / "c5-17b-son.tmp"
    tmp.write_text(json.dumps(kayit), encoding="utf8")
    tmp.replace(KOK / "c5-17b-son.json")
    print("C5_17B_KAYIT", ad, flush=True)


def devam_cifti(alan: Path) -> bool:
    zip_var = (alan / "devam.zip").is_file()
    if zip_var != (alan / "devam.json").is_file():
        raise ValueError("Eksik devam paketi")
    return zip_var


def hedef_hassasiyet_belirle(istek: str, major: int, bf16_destekli: bool) -> str:
    try:
        from egitim_17b import hassasiyet_sec
    except ImportError:
        from scripts.egitim_17b import hassasiyet_sec
    hassasiyet, _ = hassasiyet_sec(istek, major, bf16_destekli)
    return hassasiyet


def devam_hassasiyet_dogrula(kaynak: str | None, hedef: str) -> None:
    if kaynak and kaynak != hedef:
        raise ValueError(
            f"Devam paketi hassasiyeti hedef GPU ile uyumsuz: kaynak={kaynak}, hedef={hedef}"
        )


def main():
    devam = devam_cifti(Path.cwd())
    import torch
    from huggingface_hub import snapshot_download
    if torch.cuda.device_count() != 1 or os.environ["C5_17B_GPU"] not in torch.cuda.get_device_name():
        raise RuntimeError("GPU eşleşmedi")
    major, _ = torch.cuda.get_device_capability(0)
    istek_hassasiyet = os.environ.get("C5_17B_HASSASIYET") or "oto"
    hedef_hassasiyet = hedef_hassasiyet_belirle(istek_hassasiyet, major, torch.cuda.is_bf16_supported())

    veri = Path("aday.jsonl")
    dogrula_dosya(veri, VERI)
    cikti = Path("c5_17b_sft")
    cikti.mkdir()
    duman = os.environ.get("C5_17B_DUMAN") == "1"
    if devam and not duman:
        kayit = json.loads(Path("devam.json").read_text(encoding="utf8"))
        if (kayit["veri"] != VERI
                or kayit["kod"] != sha(Path("egitim_17b.py"))
                or kayit.get("model") != MODEL_ID
                or kayit.get("rev") != TABAN_REV):
            raise ValueError("Farklı deney")
        ad = kayit["ad"]
        if ad == "adaptor":
            raise ValueError("Tamamlanmış deney")
        devam_hassasiyet_dogrula(kayit.get("hassasiyet"), hedef_hassasiyet)
        dogrula_dosya(Path("devam.zip"), kayit["sha"])
        denetle(Path("devam.zip"), ad, hassasiyet=hedef_hassasiyet)
        with zipfile.ZipFile("devam.zip") as z:
            z.extractall(cikti / ad)

    model = Path(snapshot_download(
        MODEL_ID, revision=TABAN_REV,
        allow_patterns=[*TABAN_17B, "generation_config.json", "vocab.json", "merges.txt"],
    ))
    for ad, beklenen in TABAN_17B.items():
        dogrula_dosya(model / ad, beklenen)
    print("C5 1.7B doğrulandı", torch.cuda.get_device_name(), torch.__version__, VERI, flush=True)

    komut = [
        sys.executable, "-u", "egitim_17b.py",
        "--model", str(model), "--veri", str(veri), "--cikti", str(cikti),
        "--azami-uzunluk", "6144", "--seed", "0", "--arsiv-modul", "c5_17b",
        "--hassasiyet", hedef_hassasiyet,
    ]
    if os.environ.get("C5_17B_YIGIN"):
        komut += ["--yigin", os.environ["C5_17B_YIGIN"]]
    if os.environ.get("C5_17B_GRAD_CKPT") == "0":
        komut.append("--grad-ckpt-kapali")
    if duman:
        komut.append("--duman-hiz")
    subprocess.run(komut, check=True)


if __name__ == "__main__":
    main()
