"""26.12.2026 Drive arşivinden yalnızca taşınan dosyaları getir. Varsayılan mod salt okunur."""
import argparse
import hashlib
import json
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DRIVE = Path("G:/Drive'ım/Bitirme Projesi/arsiv/2026-12-26")
HASH = {
    "move.json": "21993029a0ea50bdb6bd96d399d26d1960f03def030492d574bdd98dca15dec9",
    "checkpoints.zip": "edc539a630a6e462126b4b106e29d9da1384ac3f3cadd28146adc32f0b78e9de",
    "runs.zip": "872c466fde75cf8caa3409eac336a94f32059467d9a9081618c7f0089d749c83",
    "veri.zip": "ba7d5ef705eac3014eab45a532f9fc9dc3e2c61c57f686cc8dcf45c278b170a3",
}


def kontrol(yol, sha):
    with yol.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != sha:
            raise ValueError(f"SHA-256 uyuşmuyor: {yol}")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--arsiv", type=Path, default=DRIVE)
    p.add_argument("--grup", choices=("veri", "runs", "checkpoints"))
    p.add_argument("--getir", action="store_true")
    a = p.parse_args()
    liste = a.arsiv / "move.json"
    kontrol(liste, HASH[liste.name])
    plan = json.loads(liste.read_text(encoding="utf-8-sig"))
    for ad in ([a.grup] if a.grup else ["veri", "runs", "checkpoints"]):
        paket = a.arsiv / f"{ad}.zip"
        kontrol(paket, HASH[paket.name])
        kayitlar = [k for k in plan if k["archive"] == ad]
        eksik = 0
        with zipfile.ZipFile(paket) as z:
            for k in kayitlar:
                yol = ROOT / k["path"]
                if not yol.resolve().is_relative_to(ROOT) or yol.is_symlink():
                    raise ValueError(yol)
                if z.getinfo(k["path"]).file_size != k["bytes"]:
                    raise ValueError(k["path"])
                if yol.exists():
                    kontrol(yol, k["hash"])
                    continue
                eksik += 1
                if a.getir:
                    yol.parent.mkdir(parents=True, exist_ok=True)
                    with yol.open("xb") as f:
                        try:
                            with z.open(k["path"]) as kaynak:
                                shutil.copyfileobj(kaynak, f)
                            f.flush()
                            kontrol(yol, k["hash"])
                        except BaseException:
                            f.close()
                            yol.unlink()
                            raise
        print(ad, len(kayitlar), "kayıt doğrulandı,", eksik, "getirildi" if a.getir else "yerelde eksik")


if __name__ == "__main__":
    main()
