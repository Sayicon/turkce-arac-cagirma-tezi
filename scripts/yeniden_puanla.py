"""python -m scripts.yeniden_puanla YENI_DIZIN — ağ kullanmadan eski cevapları ölçer."""
import argparse
import json
import re
from pathlib import Path

from harness.olcum import karar_noktalari, puanla


def yeniden(veri, kayit):
    noktalar = {}
    for o in map(json.loads, veri):
        for n in karar_noktalari(o):
            anahtar = o["ornek_id"], n["j"]
            if anahtar in noktalar:
                raise ValueError(f"Çift örnek {anahtar}")
            noktalar[anahtar] = o, n
    for eski in map(json.loads, kayit):
        o, n = noktalar.pop((eski["ornek_id"], eski["j"]))
        cevap = eski["cevap"]
        p = puanla(o, n, cevap | {"_hata": eski.get("hata")})
        if p["altin"] != eski["altin"]:
            raise ValueError(f"Altın karar değişmiş {p['ornek_id']}")
        yield p | {"eski_dogru": eski["davranis_dogru"]} | {
            k: eski[k] for k in ("cevap", "cikti_token", "hata") if k in eski}
    if noktalar:
        raise ValueError(f"Eksik karar sayısı {len(noktalar)}")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("dizin", type=Path)
    hedef = cli.parse_args().dizin
    hedef.mkdir(parents=True, exist_ok=False)
    rapor = ["# Yeniden puanlama v3", "",
             "Tam çağrı paydası çağrı gereken tüm kararlar. İddia ve alan ipuçları sözcük tabanlıdır.",
             "", "| Koşu | İlk | Eski doğru | Yeni doğru | Boş | Hata | İddia adayı | Tam çağrı | Soru yerine çağrı | Alan ipucu |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    atlanan = []
    kok = Path("runs/taban")
    for md in sorted(kok.glob("*.md")):
        if not md.with_suffix(".jsonl").is_file():
            atlanan.append(f"- {md.name} — ham günlük yok")
    for yol in sorted(kok.glob("*.jsonl")):
        md = yol.with_suffix(".md")
        if not md.exists():
            atlanan.append(f"- {yol.name} — rapor yok")
            continue
        ad = re.search(r"Veri: (data/bulk/[\w.-]+\.jsonl)", md.read_text(encoding="utf8"))
        if not ad:
            atlanan.append(f"- {yol.name} — veri yolu yok")
            continue
        with yol.open(encoding="utf8") as kontrol:
            if any("cevap" not in p for p in map(json.loads, kontrol)):
                atlanan.append(f"- {yol.name} — ham yanıt eksik")
                continue
        with Path(ad[1]).open(encoding="utf8") as veri, yol.open(encoding="utf8") as kayit:
            ps = list(yeniden(veri, kayit))
        with (hedef / yol.name).open("x", encoding="utf8") as f:
            for p in ps:
                print(json.dumps(p, ensure_ascii=False), file=f)

        def oran(k, grup):
            return f"{sum(bool(p.get(k)) for p in grup)}/{len(grup)}" if grup else "—"

        sutunlar = [yol.stem, sum(p["nokta"] == "ilk" for p in ps),
                    oran("eski_dogru", ps), oran("davranis_dogru", ps),
                    *(sum(p["tahmin"] == t for p in ps) for t in ("bos", "hata")),
                    sum(bool(p.get("iddia_adayi")) for p in ps),
                    oran("tam_cagri", [p for p in ps if p["altin"] == "cagir"]),
                    oran("uydurdu", [p for p in ps if p["altin"] == "sor"]),
                    oran("alan_ipucu", [p for p in ps if "alan_ipucu" in p])]
        rapor.append("| " + " | ".join(map(str, sutunlar)) + " |")
    if len(rapor) == 6:
        raise SystemExit("Puanlanabilir ham günlük yok.\n" + "\n".join(atlanan))
    print(len(rapor) - 6, "koşu")
    (hedef / "ozet.md").write_text("\n".join(rapor + ["", "## Dışarıda kalanlar", ""] + atlanan) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
