"""Doğrulanmış LoRA adaptor.zip paketini taban HF modeliyle birleştirip Q8_0 GGUF üretir.

Kullanım:
    checkpoints/c4-06b/ceviri-env/Scripts/python.exe -X utf8 -m scripts.adaptor_gguf \
        --adaptor checkpoints/c5-06b/adaptor.zip \
        --taban ../Hobby/modeller/hf/Qwen3-0.6B \
        --cikti ../Hobby/modeller/Qwen3-0.6B-c5_sft-Q8_0.gguf
"""
import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


def sha256(p: Path) -> str:
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def manifest_dogrula(adaptor_zip: Path) -> dict | None:
    manifest_yol = adaptor_zip.with_suffix(".json")
    if not manifest_yol.exists():
        return None
    k = json.loads(manifest_yol.read_text(encoding="utf8"))
    if k.get("ad") != "adaptor":
        raise ValueError(f"Beklenen 'adaptor' manifesti, bulunan: {k.get('ad')}")
    gercek = sha256(adaptor_zip)
    if k.get("sha") != gercek:
        raise ValueError(f"Adaptör SHA-256 uyuşmuyor: manifest={k.get('sha')} yerel={gercek}")
    return k


def cevir(
    adaptor_zip: Path,
    taban_dizin: str | Path,
    cikti_gguf: Path,
    *,
    cevirici: Path = Path("../Hobby/llama-convert/llama.cpp/convert_hf_to_gguf.py"),
    outtype: str = "q8_0",
    rev: str | None = None,
    zorla: bool = False,
) -> Path:
    if not adaptor_zip.exists():
        raise FileNotFoundError(f"Adaptör bulunamadı: {adaptor_zip}")
    taban_str = str(taban_dizin)
    taban_yol = Path(taban_str)
    hf_repo = not taban_yol.exists() and "/" in taban_str and not taban_str.startswith((".", "/", "\\"))
    if not taban_yol.exists() and not hf_repo:
        raise FileNotFoundError(f"Taban HF dizini bulunamadı: {taban_dizin}")
    if not cevirici.exists():
        raise FileNotFoundError(f"GGUF çevirici bulunamadı: {cevirici}")
    if cikti_gguf.exists() and not zorla:
        raise FileExistsError(f"Hedef GGUF zaten var (--zorla ile üzerine yaz): {cikti_gguf}")

    manifest = manifest_dogrula(adaptor_zip)

    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    cikti_gguf.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="gguf_merge_") as td:
        kok = Path(td)
        ad_dir = kok / "adaptor"
        merged_dir = kok / "merged"
        with zipfile.ZipFile(adaptor_zip) as z:
            if z.testzip():
                raise ValueError("Bozuk adaptör ZIP")
            z.extractall(ad_dir)

        if hf_repo:
            from huggingface_hub import snapshot_download
            hedef_rev = rev or (manifest or {}).get("rev")
            print(f"Taban HF indiriliyor (geçici): {taban_str} (rev={hedef_rev})", flush=True)
            hf_dir = kok / "taban_hf"
            snapshot_download(
                taban_str, revision=hedef_rev, local_dir=str(hf_dir),
                allow_patterns=["*.safetensors", "model.safetensors.index.json", "config.json",
                                "generation_config.json", "tokenizer.json", "tokenizer_config.json",
                                "vocab.json", "merges.txt"],
            )
            taban_kaynak = str(hf_dir)
        else:
            taban_kaynak = str(taban_yol)

        print(f"Taban yükleniyor: {taban_kaynak}", flush=True)
        model = AutoModelForCausalLM.from_pretrained(taban_kaynak, dtype=torch.bfloat16, device_map="cpu")
        tok = AutoTokenizer.from_pretrained(str(ad_dir))
        print(f"Adaptör birleştiriliyor: {adaptor_zip}", flush=True)
        model = PeftModel.from_pretrained(model, str(ad_dir)).merge_and_unload()
        merged_dir.mkdir(parents=True, exist_ok=True)
        model.save_pretrained(str(merged_dir), safe_serialization=True)
        tok.save_pretrained(str(merged_dir))
        del model

        gecici_gguf = cikti_gguf.with_suffix(".gguf.part")
        if gecici_gguf.exists():
            gecici_gguf.unlink()
        print(f"GGUF ({outtype}) üretiliyor -> {cikti_gguf}", flush=True)
        subprocess.run(
            [sys.executable, str(cevirici.resolve()), str(merged_dir),
             "--outtype", outtype, "--outfile", str(gecici_gguf.resolve())],
            check=True,
        )
        gecici_gguf.replace(cikti_gguf)
    print(f"TAMAM: {cikti_gguf} ({cikti_gguf.stat().st_size / 1e6:.1f} MB, sha256={sha256(cikti_gguf)})", flush=True)
    return cikti_gguf


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--adaptor", type=Path, required=True)
    p.add_argument("--taban", required=True, help="Yerel HF dizini veya HuggingFace repo adı (örn. Qwen/Qwen3-1.7B)")
    p.add_argument("--rev", default=None, help="HF repo revizyonu (boşsa manifestten alınır)")
    p.add_argument("--cikti", type=Path, required=True)
    p.add_argument("--cevirici", type=Path, default=Path("../Hobby/llama-convert/llama.cpp/convert_hf_to_gguf.py"))
    p.add_argument("--outtype", default="q8_0")
    p.add_argument("--zorla", action="store_true")
    a = p.parse_args()
    cevir(a.adaptor, a.taban, a.cikti, cevirici=a.cevirici, outtype=a.outtype, rev=a.rev, zorla=a.zorla)
