"""C4 eğitim adayından kök neden analizinde saptanan sorunlu/dengesiz satırları deterministik olarak temizler.

Kullanım:
    python -X utf8 -m scripts.c5_temizle data/bulk/c4_aday/aday.jsonl data/bulk/c5_temiz
"""
import argparse
import hashlib
import json
import random
import re
from collections import Counter
from pathlib import Path

from harness.olcum import _cagrilar
from scripts.c5_tani import W2C_MANTIK, W2C_RET
from scripts.karisim_denetle import tara

DIZI_SORUSU = re.compile(r"\[\s*-?\d+(?:\s*,\s*-?\d+){2,}\s*\]")


def _ilk_asistan(mesajlar):
    for m in mesajlar:
        if m.get("role") == "assistant" and not m.get("egitim_disi"):
            return m
    return None


def _ilk_kullanici(mesajlar):
    for m in mesajlar:
        if m.get("role") == "user":
            return m.get("content") or ""
    return ""


def _sinifla(o):
    """Öncelikli kesin eleme veya kota grubu etiketini döndür."""
    kaynak = o.get("kaynak") or ""
    oid = str(o.get("id") or "")
    araclar = o.get("tools") or []
    mesajlar = o.get("messages") or []
    a0 = _ilk_asistan(mesajlar)
    u0 = _ilk_kullanici(mesajlar)

    if kaynak == "bilalabic/when2call":
        if len(araclar) == 0:
            return "at:w2c_aracsiz"
        metin = (a0.get("content") or "") if a0 else ""
        if W2C_RET.search(metin) and (W2C_MANTIK.search(metin) or DIZI_SORUSU.search(u0)):
            return "at:w2c_mantik_ret"

    if kaynak == "bilalabic/xlam":
        for m in mesajlar:
            if m.get("role") != "assistant" or m.get("egitim_disi"):
                continue
            cagrilar = _cagrilar(m)
            if len(cagrilar) > 1:
                if any(x in cagrilar[:j] for j, x in enumerate(cagrilar)):
                    return "at:xlam_tekrar"
                adlar = [a for a, _ in cagrilar]
                if len(adlar) != len(set(adlar)):
                    return "kota:xlam_ayni_arac_coklu"

    if kaynak == "cekirdek" and "cesit" in oid and len(araclar) >= 15 and a0 is not None:
        if not _cagrilar(a0):
            return "kota:cesit_uzun_cagrisiz"

    return "tut"


def temizle(
    kaynak: Path,
    hedef: Path,
    *,
    azami_ayni_arac: int = 200,
    azami_cesit_uzun_cagrisiz: int = 500,
    seed: int = 42,
) -> dict:
    hedef.mkdir(parents=True, exist_ok=False)
    satirlar = []
    gruplar = {"kota:xlam_ayni_arac_coklu": [], "kota:cesit_uzun_cagrisiz": []}
    etiketler = []

    with kaynak.open(encoding="utf8") as f:
        for idx, ham in enumerate(f):
            o = json.loads(ham)
            et = _sinifla(o)
            satirlar.append((idx + 1, o["id"], o.get("kaynak", ""), ham))
            etiketler.append(et)
            if et in gruplar:
                gruplar[et].append(idx)

    rng = random.Random(seed)
    tutulan_kota = set()
    limitler = {
        "kota:xlam_ayni_arac_coklu": azami_ayni_arac,
        "kota:cesit_uzun_cagrisiz": azami_cesit_uzun_cagrisiz,
    }
    for grup, indeksler in gruplar.items():
        lim = max(0, limitler[grup])
        if len(indeksler) <= lim:
            tutulan_kota.update(indeksler)
        else:
            tutulan_kota.update(rng.sample(indeksler, lim))

    aday = hedef / "aday.jsonl"
    say = Counter()
    with aday.open("x", encoding="utf8") as out, (hedef / "islem.jsonl").open("x", encoding="utf8") as log:
        for idx, (sira, oid, src, ham) in enumerate(satirlar):
            et = etiketler[idx]
            if et == "tut" or idx in tutulan_kota:
                durum = "tut" if et == "tut" else f"kota_tut:{et.split(':', 1)[1]}"
                say[durum] += 1
                out.write(ham)
            else:
                neden = et.split(":", 1)[1]
                say[f"at:{neden}"] += 1
                print(json.dumps([sira, oid, src, neden], ensure_ascii=False), file=log)

    if not aday.stat().st_size:
        raise ValueError("Temizlenmiş aday boş.")

    with aday.open(encoding="utf8") as f:
        denetim = tara(f)
    if any(set(grup) - {"satir", "hedef_cagri", "maskeli"} for grup in denetim.values()):
        raise ValueError(f"Temizlenmiş aday kalite kontrolünden geçmedi: {denetim}")

    ozet = {
        "parametreler": {
            "azami_ayni_arac": azami_ayni_arac,
            "azami_cesit_uzun_cagrisiz": azami_cesit_uzun_cagrisiz,
            "seed": seed,
        },
        "girdi_satir": len(satirlar),
        "cikti_satir": sum(v for k, v in say.items() if not k.startswith("at:")),
        "atilan_satir": sum(v for k, v in say.items() if k.startswith("at:")),
        "islem": dict(say),
        "denetim": {k: dict(v) for k, v in denetim.items()},
    }
    for yol in (kaynak, aday):
        with yol.open("rb") as f:
            ozet[str(yol)] = hashlib.file_digest(f, "sha256").hexdigest()
    (hedef / "ozet.json").write_text(json.dumps(ozet, ensure_ascii=False, indent=2), encoding="utf8")
    return ozet


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("kaynak", type=Path)
    p.add_argument("hedef", type=Path)
    p.add_argument("--azami-ayni-arac", type=int, default=200)
    p.add_argument("--azami-cesit-uzun-cagrisiz", type=int, default=500)
    p.add_argument("--seed", type=int, default=42)
    a = p.parse_args()
    sonuc = temizle(
        a.kaynak,
        a.hedef,
        azami_ayni_arac=a.azami_ayni_arac,
        azami_cesit_uzun_cagrisiz=a.azami_cesit_uzun_cagrisiz,
        seed=a.seed,
    )
    print(json.dumps(sonuc, ensure_ascii=False, indent=2))
