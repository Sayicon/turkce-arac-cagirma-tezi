"""Bir GGUF modeli yerel llama-server ile tüm geliştirme kümelerinde sırayla ölçer (kör test HARİÇ).

Kullanım:
    python -X utf8 -m scripts.c5_olc --model ../Hobby/modeller/Qwen3-0.6B-c5_sft-Q8_0.gguf
"""
import argparse
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

GELISTIRME_KUMELERI = [
    ("bagimsiz", "data/bagimsiz/bagimsiz_v1.jsonl"),
    ("niyet_tani", "data/bulk/niyet_tani.jsonl"),
    ("onarim_tani", "data/bulk/onarim_tani.jsonl"),
    ("genel", "data/genel/genel_v1.jsonl"),
    ("massive_e5", "data/bulk/massive_e5.jsonl"),
    ("massive", "data/bulk/massive_tr.jsonl"),
    ("tam", "data/bulk/degerlendirme_v1.jsonl"),
    ("d2", "data/bulk/degerlendirme2_v2temiz.jsonl"),
]


def _bagimsiz_yol() -> Path:
    tek = Path("data/bulk/bagimsiz_v1.jsonl")
    return tek if tek.exists() else Path("data/bagimsiz/bagimsiz_v1.jsonl")


def kumeler_listesi(secili: list[str] | None = None) -> list[tuple[str, Path]]:
    bilinen = {ad for ad, _ in GELISTIRME_KUMELERI}
    if secili:
        bilinmeyen = [ad for ad in secili if ad not in bilinen]
        if bilinmeyen:
            raise ValueError(f"Tanımsız geliştirme kümesi: {bilinmeyen} (geçerli: {sorted(bilinen)})")
    sonuc = []
    for ad, yol_s in GELISTIRME_KUMELERI:
        if secili and ad not in secili:
            continue
        yol = _bagimsiz_yol() if ad == "bagimsiz" else Path(yol_s)
        if not yol.exists():
            raise FileNotFoundError(f"Geliştirme kümesi bulunamadı: {ad} -> {yol}")
        sonuc.append((ad, yol))
    return sonuc


def olc_hepsi(model_yolu: Path, *, llama_server: Path, kumeler: list[str] | None = None,
              max_tokens: int = 2048, ngl: str = "99", ctx: int = 5632, zorla: bool = False) -> list[Path]:
    if not model_yolu.exists():
        raise FileNotFoundError(f"Model bulunamadı: {model_yolu}")
    if not llama_server.exists():
        raise FileNotFoundError(f"llama-server bulunamadı: {llama_server}")

    ad = model_yolu.stem.lower()
    hedefler = kumeler_listesi(kumeler)
    yapilacak = []
    for grup, veri in hedefler:
        cikti = Path(f"runs/taban/{grup}_dusunme_{ad}.md")
        if cikti.exists() and not zorla:
            print(f"[atla] mevcut: {cikti}", flush=True)
            continue
        yapilacak.append((grup, veri, cikti))
    if not yapilacak:
        print("Tüm seçili kümeler zaten ölçülmüş.", flush=True)
        return []

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    log_yol = Path(f"runs/taban/sunucu_{ad}.log")
    log_yol.parent.mkdir(parents=True, exist_ok=True)
    uretildi = []

    with log_yol.open("ab") as log:
        server = subprocess.Popen(
            [str(llama_server.resolve()), "-m", str(model_yolu.resolve()),
             "--jinja", "--reasoning", "on", "-ngl", str(ngl), "-c", str(ctx),
             "-b", "256", "-ub", "256",
             "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0", "-np", "1", "--cache-ram", "0",
             "--port", str(port), "--host", "127.0.0.1"],
            stdout=log, stderr=log, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            for _ in range(90):
                if server.poll() is not None:
                    raise RuntimeError(f"llama-server erken kapandı: {server.returncode}")
                try:
                    if httpx.get(url + "/health", timeout=3, trust_env=False).status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(1)
            else:
                raise RuntimeError("llama-server 90 sn içinde hazır olmadı")

            for grup, veri, cikti in yapilacak:
                if zorla:
                    ham = cikti.with_suffix(".jsonl")
                    if ham.exists():
                        yedek = ham.with_suffix(f".eski_{int(time.time())}.jsonl")
                        ham.replace(yedek)
                print(f"[ölçüm] {grup} ({veri}) -> {cikti}", flush=True)
                subprocess.run(
                    [sys.executable, "-X", "utf8", "-m", "harness.olcum",
                     "--veri", str(veri), "--arka", "openai", "--url", url + "/v1",
                     "--model", ad, "--isci", "1", "--max-tokens", str(max_tokens),
                     "--cikti", str(cikti)],
                    check=True,
                )
                uretildi.append(cikti)
        finally:
            server.terminate()
            server.wait(timeout=15)
    return uretildi


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--llama-server", type=Path, default=Path("../Hobby/llama-cuda/llama-server.exe"))
    p.add_argument("--kumeler", nargs="*", default=None)
    p.add_argument("--max-tokens", type=int, default=2048)
    p.add_argument("--ngl", default="99")
    p.add_argument("--ctx", type=int, default=5632)
    p.add_argument("--zorla", action="store_true")
    a = p.parse_args()
    olc_hepsi(a.model, llama_server=a.llama_server, kumeler=a.kumeler, max_tokens=a.max_tokens, ngl=a.ngl, ctx=a.ctx, zorla=a.zorla)
