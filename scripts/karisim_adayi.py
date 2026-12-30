"""Özgün karışımı koruyarak hedefleri denetlenmiş ayrı bir aday ve işlem günlüğü üret."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from harness.calisma import dogrula
from scripts.karisim_denetle import tara


def ayir(o):
    """Maskeli çağrıyı koru. Yalnız eşleşen tek araç yanıtının hata sözleşmesini güncelle."""
    semalar = {a["function"]["name"]: a for a in o["tools"] or []}
    mesajlar = o["messages"]
    degisti = False
    for i, m in enumerate(mesajlar):
        if m["role"] != "assistant":
            continue
        for c in m.get("tool_calls") or []:
            hata = dogrula(c, semalar)
            if not m.get("egitim_disi"):
                if hata:
                    return "ret_" + hata["error"]["code"]
                continue
            if not hata or len(m["tool_calls"]) != 1 or i + 1 >= len(mesajlar):
                return "ret_onarim"
            yanit = mesajlar[i + 1]
            if yanit["role"] != "tool" or not c.get("id") or yanit.get("tool_call_id") != c["id"]:
                return "ret_baglanti"
            eski = yanit.get("content")
            try:
                kayit = json.loads(eski) if isinstance(eski, str) else eski
                kod = kayit["error"]["code"]
            except (json.JSONDecodeError, TypeError, KeyError):
                return "ret_bozuk_onarim"
            if not isinstance(kod, str) or not kod.strip():
                return "ret_bozuk_onarim"
            if kod != hata["error"]["code"]:
                yanit["content"] = json.dumps(hata, ensure_ascii=False) if isinstance(eski, str) else hata
                degisti = True
    return "onarim_guncel" if degisti else "ayni"


def uret(kaynak, hedef):
    hedef.mkdir(parents=True, exist_ok=False)
    aday = hedef / "aday.jsonl"
    say = Counter()
    with kaynak.open(encoding="utf8") as g, aday.open("x", encoding="utf8") as f, (
        hedef / "islem.jsonl"
    ).open("x", encoding="utf8") as log:
        for sira, satir in enumerate(g, 1):
            o = json.loads(satir)
            sonuc = ayir(o)
            say[sonuc] += 1
            if sonuc != "ayni":
                print(json.dumps([sira, o["id"], o["kaynak"], sonuc]), file=log)
            if not sonuc.startswith("ret_"):
                f.write(satir if sonuc == "ayni" else json.dumps(o, ensure_ascii=False) + "\n")
    if not say["ayni"] and not say["onarim_guncel"]:
        raise ValueError("Boş eğitim adayı. Ret günlüğünü kontrol edin.")
    with aday.open(encoding="utf8") as f:
        denetim = tara(f)
    if any(set(grup) - {"satir", "hedef_cagri", "maskeli"} for grup in denetim.values()):
        raise ValueError(f"Aday kalite kontrolünden geçmedi {denetim}")
    ozet = {"islem": say, "denetim": denetim}
    for yol in (kaynak, aday):
        with yol.open("rb") as f:
            ozet[str(yol)] = hashlib.file_digest(f, "sha256").hexdigest()
    (hedef / "ozet.json").write_text(json.dumps(ozet, indent=2), encoding="utf8")
    print(ozet)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("kaynak", type=Path)
    cli.add_argument("hedef", type=Path)
    a = cli.parse_args()
    uret(a.kaynak, a.hedef)
