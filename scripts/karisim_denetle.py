"""Eğitim hedeflerini çalışma zamanı ve JSON Schema ile karşılaştırır. Veri değiştirmez."""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from jsonschema import Draft202012Validator

from harness.calisma import dogrula


def tara(satirlar):
    say = defaultdict(Counter)
    for satir in satirlar:
        o = json.loads(satir)
        grup = say[o["kaynak"]]
        grup["satir"] += 1
        semalar = {a["function"]["name"]: a for a in o["tools"] or []}
        sorun = False
        for i, m in enumerate(o["messages"]):
            if m["role"] != "assistant":
                continue
            for c in m.get("tool_calls") or []:
                hata = dogrula(c, semalar)
                kod = hata["error"]["code"] if hata else "ok"
                if m.get("egitim_disi"):
                    grup["maskeli"] += 1
                    mesajlar = o["messages"]
                    if i + 1 >= len(mesajlar) or mesajlar[i + 1].get("role") != "tool":
                        grup["eksik_onarim_sonucu"] += 1
                        continue
                    sonuc = mesajlar[i + 1].get("content")
                    try:
                        kayit = json.loads(sonuc) if isinstance(sonuc, str) else sonuc
                        beklenen = kayit["error"]["code"]
                    except (json.JSONDecodeError, KeyError, TypeError):
                        grup["bozuk_onarim_sonucu"] += 1
                        continue
                    if beklenen != kod:
                        grup[f"uyusmazlik_{beklenen}_{kod}"] += 1
                    continue
                grup["hedef_cagri"] += 1
                if hata:
                    sorun = True
                    grup["ret"] += 1
                    grup[kod] += 1
                f = c["function"]
                if f["name"] in semalar:
                    alan = f.get("arguments", {})
                    if isinstance(alan, str):
                        try:
                            alan = json.loads(alan)
                        except json.JSONDecodeError:
                            grup["sema_degerlendirilemedi"] += 1
                            continue
                    sema = semalar[f["name"]]["function"]["parameters"]
                    if not Draft202012Validator(sema).is_valid(alan):
                        grup["sema_reddi"] += 1
                else:
                    grup["semasiz"] += 1
        if sorun:
            grup["retli_satir"] += 1
    return dict(say)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("veri", type=Path)
    with p.parse_args().veri.open(encoding="utf-8") as dosya:
        print(json.dumps(tara(dosya), indent=2, sort_keys=True))
