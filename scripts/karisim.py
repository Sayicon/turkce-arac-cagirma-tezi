"""Eğitim karışımı: bizim veri (çekirdek, tamamı) + hazır setlerden oranla örneklem.

Oranlar son karışımdaki paydır (veri büyüdükçe aynı oran korunur):
  .venv/Scripts/python -X utf8 scripts/karisim.py --cekirdek data/bulk/egitim_v3.sft.jsonl --ad c_sft \
      --oran bilalabic=0.30 itu=0.15
Kol b (yalnız hazır setler) için --cekirdek verilmez, --toplam ile boyut verilir.
Hazır setlerden atılanlar:
- dış veri taramasında (runs/dis_tarama) DeepSeek'in yanlış eylem dediği örnekler,
- değerlendirmeye ayrılmış (görülmemiş, E3) araçlara benzeyen araç içerenler (ad parçaları + eş anlamlılar).
Çıktı: data/bulk/karisim_<ad>.jsonl (karıştırılmış) + data/karisim_<ad>.md
"""
import argparse
import collections
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from harness.tools import HELDOUT  # noqa: E402

DIS = {"bilalabic": ROOT / "data/bulk/dis_bilalabic.jsonl", "itu": ROOT / "data/bulk/dis_itu.jsonl"}
ES = {"add": "create", "new": "create", "make": "create", "start": "set", "log": "add", "record": "add",
      "find": "search", "query": "search", "lookup": "search", "notes": "note", "expenses": "expense",
      "timers": "timer", "habits": "habit", "shopping": "shop", "grocery": "shop"}


def _parcalar(ad: str) -> set[str]:
    p = re.split(r"[_\W]+|(?<=[a-z])(?=[A-Z])", ad)
    return {ES.get(x.lower(), x.lower()) for x in p if x}


HELDOUT_PARCA = [_parcalar(a) for a in HELDOUT]


def heldout_benzeri(o) -> bool:
    for t in o["tools"]:
        p = _parcalar(t["function"]["name"])
        if any(h <= p for h in HELDOUT_PARCA):
            return True
    return False


def yanlislar() -> set[str]:
    """Taramada yanlış eylem işaretlenen örnek kimlikleri (bilalabic: id aynı; itu: itu-<sıra>)."""
    ids = set()
    for ad in ("bilalabic", "ituperceptron"):
        yol = ROOT / f"runs/dis_tarama/{ad}.jsonl"
        if yol.exists():
            for s in open(yol, encoding="utf-8"):
                k = json.loads(s)
                if k["yargi"].get("eylem") != k["yargi"].get("dogru_eylem"):
                    ids.add(k["id"])
    return ids


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cekirdek", help="bizim dışa aktarım (sft / kontrol / dogal)")
    p.add_argument("--oran", nargs="*", default=[], help="set=pay, son karışımdaki pay (ör. bilalabic=0.30)")
    p.add_argument("--toplam", type=int, help="çekirdek yokken karışım boyutu")
    p.add_argument("--ad", required=True)
    p.add_argument("--seed", type=int, default=0)
    a = p.parse_args()
    rng = random.Random(a.seed)
    oran = {k: float(v) for k, v in (x.split("=") for x in a.oran)}
    cekirdek = [json.loads(s) for s in open(a.cekirdek, encoding="utf-8")] if a.cekirdek else []
    toplam = round(len(cekirdek) / (1 - sum(oran.values()))) if cekirdek else a.toplam
    yanlis = yanlislar()
    rapor = [f"# Karışım {a.ad}", "", f"Çekirdek: {a.cekirdek or '-'} ({len(cekirdek)}) · hedef toplam {toplam}", "",
             "| Set | Pay | Havuz | Atılan: tarama yanlışı | Atılan: görülmemiş araca benzer | Alınan |",
             "|---|---|---|---|---|---|"]
    karisim = [dict(o, kaynak=o.get("kaynak", "cekirdek")) for o in cekirdek]
    for ad, pay in oran.items():
        havuz = [json.loads(s) for s in open(DIS[ad], encoding="utf-8")]
        say = collections.Counter()
        temiz = []
        for o in havuz:
            if o["id"] in yanlis:
                say["yanlis"] += 1
            elif heldout_benzeri(o):
                say["heldout"] += 1
            else:
                temiz.append(o)
        n = min(round(toplam * pay), len(temiz))
        karisim += rng.sample(temiz, n)
        rapor.append(f"| {ad} | %{100 * pay:.0f} | {len(havuz)} | {say['yanlis']} | {say['heldout']} | {n} |")
    rng.shuffle(karisim)
    cikti = ROOT / f"data/bulk/karisim_{a.ad}.jsonl"
    with open(cikti, "w", encoding="utf-8") as f:
        for o in karisim:
            f.write(json.dumps(o, ensure_ascii=False) + "\n")
    kaynak = collections.Counter(o["kaynak"].split("/")[0] for o in karisim)
    rapor += ["", f"Toplam: **{len(karisim)}** · " + " · ".join(f"{k} {v} (%{100 * v / len(karisim):.0f})"
                                                            for k, v in kaynak.most_common())]
    (ROOT / f"data/karisim_{a.ad}.md").write_text("\n".join(rapor) + "\n", encoding="utf-8")
    print("\n".join(rapor))


if __name__ == "__main__":
    main()
