"""Yeni araçlar geliştirme kümesinden 4 alan × 5 hata × 5 örnek. Kör test değildir."""
from collections import defaultdict
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from harness.calisma import dogrula

TURLER = ("eksik", "tip", "fazla", "alan_adi", "arac_adi")


def boz(o, tur):
    semalar = {a["function"]["name"]: a for a in o["araclar"]}
    altin = o["mesajlar"][-1]
    c, = altin["tool_calls"]
    if dogrula(c, semalar):
        raise ValueError("Referans geçersiz")
    hatali = deepcopy(c)
    hatali["id"] = "onceki"
    f = hatali["function"]
    p = semalar[f["name"]]["function"]["parameters"]
    arg = json.loads(f["arguments"]) if isinstance(f["arguments"], str) else f["arguments"]
    if tur in ("eksik", "tip", "alan_adi"):
        if not p.get("required"):
            return None
        alan = sorted(p["required"])[0]
        if tur == "eksik":
            del arg[alan]
        elif tur == "tip":
            arg[alan] = None
        else:
            arg[alan + "_x"] = arg.pop(alan)
    elif tur == "fazla":
        arg["extra_field"] = "x"
    elif tur == "arac_adi":
        f["name"] += "_v2"
    else:
        raise ValueError(tur)
    f["arguments"] = json.dumps(arg, ensure_ascii=False)
    hata = dogrula(hatali, semalar)
    if not hata:
        raise ValueError("Bozuk çağrı reddedilmedi")
    onek = o["mesajlar"][:-1]
    mesajlar = onek + [
        {"role": "assistant", "content": "", "tool_calls": [hatali]},
        {"role": "tool", "tool_call_id": hatali["id"], "name": f["name"],
         "content": json.dumps(hata, ensure_ascii=False)}, altin]
    return o | {"ornek_id": "onarim-" + o["ornek_id"], "onarim_girdisi": len(onek),
                "bozma": tur, "hata_kodu": hata["error"]["code"], "mesajlar": mesajlar}


def hazirla(ornekler):
    gruplar = defaultdict(list)
    for o in ornekler:
        if o["hucre"]["karar"] == "cagir":
            gruplar[o["ornek_id"].split("-")[0]].append(o)
    if len(gruplar) != 4:
        raise ValueError("Dört alan bekleniyor")
    for ad in sorted(gruplar):
        havuz = sorted(gruplar[ad], key=lambda o: hashlib.sha256(o["ornek_id"].encode()).digest())
        for tur in TURLER:
            adet = 0
            for o in havuz.copy():
                sonuc = boz(o, tur)
                if sonuc:
                    havuz.remove(o)
                    yield sonuc
                    adet += 1
                if adet == 5:
                    break
            if adet != 5:
                raise ValueError(f"Yetersiz örnek {ad} {tur}")


if __name__ == "__main__":
    dizin = Path("data/bulk")
    with (dizin / "bagimsiz_v1.jsonl").open(encoding="utf8") as f:
        veri = list(hazirla(map(json.loads, f)))
    with (dizin / "onarim_tani.jsonl").open("x", encoding="utf8") as f:
        for o in veri:
            print(json.dumps(o, ensure_ascii=False), file=f)
