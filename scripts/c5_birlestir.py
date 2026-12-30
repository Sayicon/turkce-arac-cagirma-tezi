"""Temizlenmiş çekirdek (c5_temiz) ile yargıçtan geçmiş yeni C5 dalgalarını birleştirip doğrular.

Kullanım:
    python -X utf8 -m scripts.c5_birlestir --temiz data/bulk/c5_temiz/aday.jsonl \
        --dalgalar runs/c5_dalga_ds/final.jsonl runs/c5_dalga_qw/final.jsonl \
        --hedef data/bulk/c5_aday
"""
import argparse
import hashlib
import json
import random
from collections import Counter
from pathlib import Path

from harness import disa_aktar
from harness.c5_tohum import korunan_arac_adlari
from scripts.c5_tani import egitim
from scripts.karisim_denetle import tara

ROOT = Path(__file__).resolve().parent.parent


def varsayilan_eval_yollari(kok: Path = ROOT) -> list[Path]:
    """Beyan edilen tüm geliştirme/değerlendirme kümelerinin açık envanteri."""
    bagimsiz = sorted((kok / "data" / "bagimsiz").glob("*.jsonl"))
    return [
        *bagimsiz,
        kok / "data" / "bulk" / "degerlendirme_v1.jsonl",
        kok / "data" / "bulk" / "degerlendirme2_v2temiz.jsonl",
        kok / "data" / "bulk" / "massive_e5.jsonl",
        kok / "data" / "bulk" / "niyet_tani.jsonl",
        kok / "data" / "genel" / "genel_v1.jsonl",
    ]


def _degerlendirme_metinleri(eval_yollari: list[Path] | None = None, *, kati: bool = True) -> tuple[set[str], list[str]]:
    """Değerlendirme kümelerindeki ilk kullanıcı metinleri (casefold + strip).

    kati=True iken beklenen dosyalardan biri eksikse fail-closed (FileNotFoundError) verir.
    """
    yollar = list(eval_yollari) if eval_yollari is not None else varsayilan_eval_yollari()
    if not yollar:
        raise FileNotFoundError("Değerlendirme dosya envanteri boş")
    eksikler = [str(p) for p in yollar if not p.exists()]
    if eksikler and kati:
        raise FileNotFoundError(f"Eksik değerlendirme dosyaları (doğrulanamadı): {eksikler}")

    metinler = set()
    denetlenen = []
    for p in yollar:
        if not p.exists():
            continue
        denetlenen.append(str(p))
        for satir in p.read_text(encoding="utf8").splitlines():
            satir = satir.strip()
            if not satir:
                continue
            o = json.loads(satir)
            msj = o.get("mesajlar") or o.get("messages") or []
            u = next((m.get("content") or "" for m in msj if m.get("role") == "user"), "")
            u_norm = u.strip().casefold()
            if u_norm:
                metinler.add(u_norm)
    return metinler, denetlenen


def _ilk_kullanici_norm(mesajlar: list[dict]) -> str:
    u = next((m.get("content") or "" for m in mesajlar if m.get("role") == "user"), "")
    return u.strip().casefold()


def birlestir(
    temiz_yol: Path,
    dalga_yollari: list[Path],
    hedef: Path,
    *,
    seed: int = 42,
    eval_yollari: list[Path] | None = None,
    kati_eval: bool = True,
) -> dict:
    deg_metin, denetlenen_eval = _degerlendirme_metinleri(eval_yollari, kati=kati_eval)
    korunan = korunan_arac_adlari()

    satirlar = []
    gorulen_id = set()
    say = Counter()

    with temiz_yol.open(encoding="utf8") as f:
        for ham in f:
            ham_s = ham.strip()
            if not ham_s:
                continue
            o = json.loads(ham_s)
            oid = o["id"]
            if oid in gorulen_id:
                raise ValueError(f"Yinelenen kimlik (temiz): {oid}")
            if _ilk_kullanici_norm(o.get("messages") or []) in deg_metin:
                say["at:temiz_metin_ortusme"] += 1
                continue
            gorulen_id.add(oid)
            satirlar.append(ham if ham.endswith("\n") else ham + "\n")
            say["temiz"] += 1

    yeni_alt = Counter()
    for yol in dalga_yollari:
        with yol.open(encoding="utf8") as f:
            for ham in f:
                ham = ham.strip()
                if not ham:
                    continue
                o = json.loads(ham)
                oid = o["ornek_id"]
                if oid in gorulen_id:
                    raise ValueError(f"Yinelenen kimlik (yeni): {oid}")
                sft_satir = disa_aktar.sft(o)
                arac_adlari = {a["function"]["name"] for a in sft_satir["tools"] if isinstance(a, dict)}
                kesisim = arac_adlari & korunan
                if kesisim:
                    raise ValueError(f"Korunan değerlendirme aracı yeni dalgada bulundu ({oid}): {kesisim}")
                if _ilk_kullanici_norm(sft_satir["messages"]) in deg_metin:
                    say["at:yeni_metin_ortusme"] += 1
                    continue
                sft_satir["kaynak"] = "cekirdek/c5"
                gorulen_id.add(oid)
                satirlar.append(json.dumps(sft_satir, ensure_ascii=False) + "\n")
                say["yeni"] += 1
                alan = str(o.get("hucre", {}).get("alan", "diger")).split(":")[0]
                islem = str(o.get("hucre", {}).get("islem", "-"))
                yeni_alt[f"{alan}/{islem}"] += 1

    if not satirlar:
        raise ValueError("Boş C5 birleşik adayı (tüm kaynaklar boş veya elendi)")

    hedef.mkdir(parents=True, exist_ok=False)
    rng = random.Random(seed)
    rng.shuffle(satirlar)

    aday = hedef / "aday.jsonl"
    with aday.open("x", encoding="utf8") as out:
        out.writelines(satirlar)

    with aday.open(encoding="utf8") as f:
        denetim = tara(f)
    if not denetim or any(set(grup) - {"satir", "hedef_cagri", "maskeli"} for grup in denetim.values()):
        raise ValueError(f"C5 birleşik aday kalite kontrolünden geçmedi: {denetim}")

    kok_say = egitim(aday)
    ozet = {
        "seed": seed,
        "temiz_yol": str(temiz_yol),
        "dalga_yollari": [str(p) for p in dalga_yollari],
        "toplam_satir": len(satirlar),
        "temiz_satir": say["temiz"],
        "yeni_satir": say["yeni"],
        "ortusme": {
            "temiz_atilan": say["at:temiz_metin_ortusme"],
            "yeni_atilan": say["at:yeni_metin_ortusme"],
            "denetlenen_eval_sayisi": len(denetlenen_eval),
            "denetlenen_eval": denetlenen_eval,
        },
        "yeni_dagilim": dict(yeni_alt.most_common()),
        "denetim": {k: dict(v) for k, v in denetim.items()},
        "egitim_sayac": dict(kok_say),
    }
    with aday.open("rb") as f:
        ozet["sha256"] = hashlib.file_digest(f, "sha256").hexdigest()
    (hedef / "ozet.json").write_text(json.dumps(ozet, ensure_ascii=False, indent=2), encoding="utf8")
    return ozet


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--temiz", type=Path, required=True)
    p.add_argument("--dalgalar", type=Path, nargs="+", required=True)
    p.add_argument("--hedef", type=Path, required=True)
    p.add_argument("--seed", type=int, default=42)
    a = p.parse_args()
    sonuc = birlestir(a.temiz, a.dalgalar, a.hedef, seed=a.seed)
    print(json.dumps(sonuc, ensure_ascii=False, indent=2))
