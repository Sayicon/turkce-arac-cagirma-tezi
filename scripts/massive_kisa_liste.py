"""MASSIVE için doğru aracın listede kalmasını garanti eden tanısal deney."""
import hashlib
import json
from pathlib import Path


def kisalt(o, n=5):
    adlar = [t["function"]["name"] for t in o["araclar"]]
    dogru = set(o["massive_gt"])
    if len(set(adlar)) != len(adlar) or not dogru.issubset(adlar) or not 0 < len(dogru) < n <= len(adlar):
        raise ValueError(o["ornek_id"])
    # İki tercih varyantı için aynı çeldiricileri seç, özgün bağıl sırayı koru.
    def anahtar(ad):
        return hashlib.sha256(f"{o['seed_id']}|{ad}".encode()).digest()

    secim = dogru | set(sorted(set(adlar) - dogru, key=anahtar)[:n - len(dogru)])
    return o | {"araclar": [a for a in o["araclar"] if a["function"]["name"] in secim]}


if __name__ == "__main__":
    bulk = Path("data/bulk")
    with (bulk / "massive_tr.jsonl").open(encoding="utf8") as f:
        ornekler = [kisalt(o) for o in map(json.loads, f)]
    with (bulk / "massive_tani5.jsonl").open("x", encoding="utf8") as f:
        for o in ornekler:
            print(json.dumps(o, ensure_ascii=False), file=f)
