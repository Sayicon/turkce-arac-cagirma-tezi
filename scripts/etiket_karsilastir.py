"""Bağımsız etiketleri (insan ya da LLM) hattın kararlarıyla karşılaştırır.

Kullanım: .venv/Scripts/python scripts/etiket_karsilastir.py --run pilot1 --etiket "sonnet_*.csv"
Hattın kararı: anahtar.json (kod+yargıç kabul/ret) ve judge.jsonl (DeepSeek ölçütleri).
"Kullanılabilir" = iyi ya da kusurlu.
"""
import argparse
import collections
import csv
import json

from harness.client import ROOT


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--run", required=True)
    p.add_argument("--etiket", default="etiketler.csv", help="etiket/ altında dosya ya da glob")
    a = p.parse_args()
    dizin = ROOT / "runs" / a.run / "etiket"
    anahtar = {int(k): v for k, v in json.loads((dizin / "anahtar.json").read_text(encoding="utf-8")).items()}
    yargi = {}
    yol_j = ROOT / "runs" / a.run / "judge.jsonl"
    if yol_j.exists():
        yargi = {(j := json.loads(x))["ornek_id"]: j for x in yol_j.read_text(encoding="utf-8").splitlines()}

    etiket = {}
    for yol in sorted(dizin.glob(a.etiket)):
        with open(yol, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r.get("etiket", "").strip():
                    etiket[int(r["no"])] = {"etiket": r["etiket"].strip(), "olcut": r.get("olcut", ""), "not": r.get("not", "")}
    eksik = sorted(set(anahtar) - set(etiket))
    print(f"Etiketli: {len(etiket)}/{len(anahtar)}" + (f" · eksik: {eksik}" if eksik else ""))

    kullanilir = lambda e: e in ("iyi", "kusurlu")
    tablo = collections.Counter()
    for no, e in etiket.items():
        tablo[(anahtar[no]["kaynak"], e["etiket"])] += 1
    print("\n| Hattın kararı | iyi | kusurlu | kullanilamaz |\n|---|---|---|---|")
    for k in ("kabul", "ret"):
        print(f"| {k} | {tablo[(k, 'iyi')]} | {tablo[(k, 'kusurlu')]} | {tablo[(k, 'kullanilamaz')]} |")

    kabul = [no for no in etiket if anahtar[no]["kaynak"] == "kabul"]
    ret = [no for no in etiket if anahtar[no]["kaynak"] == "ret"]
    if kabul:
        iyi_oran = sum(kullanilir(etiket[n]["etiket"]) for n in kabul) / len(kabul)
        print(f"\nKabul edilenlerin kullanılabilir oranı (hattın isabeti): %{100 * iyi_oran:.0f} ({len(kabul)} örnek)")
    if ret:
        ret_oran = sum(not kullanilir(etiket[n]["etiket"]) for n in ret) / len(ret)
        print(f"Reddedilenlerin gerçekten kullanılamaz oranı: %{100 * ret_oran:.0f} ({len(ret)} örnek)")

    # DeepSeek ile örnek düzeyinde uyum (yargıcın gördüğü örnekler)
    ortak = [(n, yargi[anahtar[n]["ornek_id"]]["etiket"]) for n in etiket if anahtar[n]["ornek_id"] in yargi]
    if ortak:
        uyum = sum(kullanilir(etiket[n]["etiket"]) == kullanilir(y) for n, y in ortak) / len(ortak)
        print(f"DeepSeek yargıcıyla kullanılabilir/kullanılamaz uyumu: %{100 * uyum:.0f} ({len(ortak)} örnek)")

    print("\n## Hattın kabul edip etiketçinin kullanılamaz dediği örnekler")
    for n in sorted(kabul):
        if not kullanilir(etiket[n]["etiket"]):
            print(f"- {n} ({anahtar[n]['ornek_id']}) [{etiket[n]['olcut']}] {etiket[n]['not']}")
    print("\n## Hattın reddedip etiketçinin kullanılabilir dediği örnekler")
    for n in sorted(ret):
        if kullanilir(etiket[n]["etiket"]):
            print(f"- {n} ({anahtar[n]['ornek_id']}) hattın nedeni: {', '.join(anahtar[n]['ihlaller']) or 'yargıç'}"
                  f" · etiketçi: {etiket[n]['etiket']} {etiket[n]['not']}")
    olcut = collections.Counter(o for e in etiket.values() for o in e["olcut"].replace(",", ";").split(";") if o.strip())
    print("\nEtiketçinin işaretlediği ölçütler:", dict(olcut.most_common()))


if __name__ == "__main__":
    main()
