"""Elle kontrol için kör örneklem: okunacak Markdown + doldurulacak CSV.

Kullanım: .venv/Scripts/python scripts/etiket_hazirla.py --run pilot1 [--kabul 80 --ret 20]
Kod/yargıç kararları dosyalarda görünmez; eşleştirme runs/<run>/etiket/anahtar.json'da durur
(etiketleme bitene kadar açma). Etiket: iyi | kusurlu | kullanilamaz (specs/04 kontrol kılavuzu).
"""
import argparse
import collections
import csv
import json
import random

from harness.client import ROOT


def imza(arac: dict) -> str:
    """calendar_create_event(title*, start*, all_day, ...): * zorunlu, enum değerleri | ile."""
    p = arac["function"]["parameters"]
    parca = []
    for ad, s in p["properties"].items():
        enum = s.get("enum") or s.get("items", {}).get("enum")
        parca.append(ad + ("*" if ad in p["required"] else "") + (f"={'|'.join(enum)}" if enum else ""))
    return f"`{arac['function']['name']}({', '.join(parca)})`"


def _arac_tablosu() -> list[str]:
    from harness.tools import TOOLS
    sat = ["## Araçlar (specs/02)", "", "`*` zorunlu argüman. Teknik değerler İngilizce: `open`=açık (bitmemiş), "
           "`done`=tamamlanmış, `overdue`=gecikmiş, `high/medium/low`=yüksek/orta/düşük öncelik, "
           "`mon..sun`=pazartesi..pazar. Tarih-saat ISO: `2026-11-12T15:30:00+03:00`. "
           "Silme araçlarında onayı uygulama ister, model değil.", "", "| Araç | Ne yapar |", "|---|---|"]
    for t in TOOLS.values():
        sat.append(f"| {imza(t)} | {t['function']['description']} |")
    return sat + [""]


def _oku(yol):
    return [json.loads(x) for x in yol.read_text(encoding="utf-8").splitlines()] if yol.exists() else []


def _katmanli(ornekler, n, rng):
    """Karar sınıflarından orantılı, her sınıftan en az 1; aynı tohumdan en fazla 1 örnek."""
    tohum_basi = {}
    for o in rng.sample(ornekler, len(ornekler)):
        tohum_basi.setdefault(o["seed_id"], o)
    gruplar = collections.defaultdict(list)
    for o in tohum_basi.values():
        gruplar[o["hucre"]["karar"]].append(o)
    toplam = sum(len(g) for g in gruplar.values())
    secim = []
    for g in gruplar.values():
        secim += g[:max(1, round(n * len(g) / max(1, toplam)))]
    return secim[:n]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--run", required=True)
    p.add_argument("--kabul", type=int, default=80)
    p.add_argument("--ret", type=int, default=20)
    p.add_argument("--seed", type=int, default=7)
    a = p.parse_args()
    rng = random.Random(a.seed)
    dizin = ROOT / "runs" / a.run
    final = _oku(dizin / "final.jsonl") or _oku(dizin / "accepted.jsonl")
    final_id = {o["ornek_id"] for o in final}
    ret = [o for o in _oku(dizin / "rejected.jsonl") if o["mesajlar"]]
    ret += [o for o in _oku(dizin / "accepted.jsonl") if o["ornek_id"] not in final_id]  # yargıcın reddettikleri
    secim = [("kabul", o) for o in _katmanli(final, a.kabul, rng)] + [("ret", o) for o in _katmanli(ret, a.ret, rng)]
    rng.shuffle(secim)

    out = dizin / "etiket"
    out.mkdir(exist_ok=True)
    md = ["# Elle kontrol", "",
          "Her örneği oku, `etiketler.csv`'de aynı numaranın `etiket` sütununa yaz: "
          "`iyi` · `kusurlu` (yalnız üslup kusuru, kullanılır) · `kullanilamaz` (yanlış alışkanlık öğretir).",
          "Ölçütler: specs/04-dogrulayici.md → Kontrol kılavuzu (D1–D6).", "",
          "Araç çağrıları ve 🔧 sonuçları kodla üretildi (model yazmadı): teknik olarak doğrular. Bakılacak şey, "
          "kullanıcının cümlesinden bu çağrının çıkıp çıkmadığı ve asistanın doğru davranışı seçip seçmediği.", ""]
    md += _arac_tablosu()
    anahtar = {}
    for no, (kaynak, o) in enumerate(secim, 1):
        anahtar[no] = {"ornek_id": o["ornek_id"], "kaynak": kaynak, "ihlaller": o.get("ihlaller", [])}
        md += [f"## {no}", "", f"*{o['sistem'].splitlines()[1]} · {o['sistem'].splitlines()[3]}*", "",
               "Sunulan araçlar: " + " · ".join(imza(a) for a in o.get("araclar", [])), ""]
        for m in o["mesajlar"]:
            if m["role"] == "tool":
                md.append(f"- 🔧 sonuç `{m['content'][:260]}`")
            elif m.get("tool_calls"):
                for c in m["tool_calls"]:
                    md.append(f"- 🤖 çağrı `{c['function']['name']}({c['function']['arguments']})`")
            else:
                md.append(f"- {'👤' if m['role'] == 'user' else '🤖'} {m['content']}")
        md.append("")
    # Etiketleme başlamış olabilir: CSV ve anahtar varsa ASLA üzerine yazılmaz; yalnız okuma dosyası yenilenir.
    yol_anahtar = out / "anahtar.json"
    if yol_anahtar.exists():
        eski = {int(k): v["ornek_id"] for k, v in json.loads(yol_anahtar.read_text(encoding="utf-8")).items()}
        if eski != {k: v["ornek_id"] for k, v in anahtar.items()}:
            raise SystemExit("Seçim mevcut anahtar.json ile uyuşmuyor; ornekler.md yazılmadı (etiketler korunuyor).")
    (out / "ornekler.md").write_text("\n".join(md), encoding="utf-8")
    if not (out / "etiketler.csv").exists():
        with open(out / "etiketler.csv", "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["no", "etiket", "not"])
            w.writerows([[no, "", ""] for no in anahtar])
    if not yol_anahtar.exists():
        yol_anahtar.write_text(json.dumps(anahtar, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(secim)} örnek ({sum(k == 'kabul' for k, _ in secim)} kabul, {sum(k == 'ret' for k, _ in secim)} ret) → {out}")


if __name__ == "__main__":
    main()
