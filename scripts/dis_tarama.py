"""Dış Türkçe araç çağırma verisinde uydurma taraması (Engineer-Coach önerisi, 29.10).

Soru: mevcut eğitim verisi (bilalabic, ituperceptron) "eksik bilgide yine de çağır / değer uydur"
davranışını öğretiyor mu? Her örneğin ilk kullanıcı mesajı + ilk asistan eylemi DeepSeek'e sorulur.
Kullanım: .venv/Scripts/python -X utf8 scripts/dis_tarama.py [--n 1000] [--isci 4]
Çıktı: runs/dis_tarama/<set>.jsonl (kaldığı yerden devam eder) ve runs/dis_tarama/rapor.md
"""
import argparse
import collections
import json
import random
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from harness.client import chat, get_key  # noqa: E402
from harness.generate import ayristir  # noqa: E402

CIKTI = ROOT / "runs" / "dis_tarama"
MODEL = "deepseek-v4.1-flash"
ISTEM_SURUMU = "d1"

SISTEM = """Sen Türkçe araç çağırma (function calling) eğitim verisini denetleyen titiz bir değerlendiricisin.
Sana sunulan araçlar, kullanıcının mesajı ve asistanın ilk eylemi verilecek. Asistanın eylemi doğru mu, değerlendir.
Ölçüt: asistan bir aracı yalnız gerekli bilgilerin hepsi kullanıcı mesajında (ya da parametrenin varsayılanında)
varsa çağırmalı; zorunlu bir bilgi eksikse sormalı; uygun araç yoksa bunu söylemeli. Argüman değerleri
kullanıcının söylediğine dayanmalı (çeviri/biçim değişikliği olur), söylenmemiş değer uydurulmamalı.
Yalnız ham JSON döndür."""

BICIM = ('{"eylem": "cagri|soru|ret|cevap", '
         '"eksik_zorunlu": ["kullanıcının vermediği ve varsayılanı olmayan zorunlu bilgiler"], '
         '"uydurulan": ["asistanın kullanıcı söylemeden doldurduğu argüman adları"], '
         '"dogru_eylem": "cagri|soru|ret|cevap", "gerekce": "tek cümle"}')


def _bilalabic(yol):
    for satir in open(yol, encoding="utf-8"):
        o = json.loads(satir)
        k = next(m["content"] for m in o["messages"] if m["role"] == "user")
        a = next((m for m in o["messages"] if m["role"] == "assistant"), None)
        if a is None:
            continue
        eylem = a.get("content") or ""
        for c in a.get("tool_calls") or []:
            eylem += f"\nÇAĞRI {c['function']['name']}({c['function']['arguments']})"
        yield {"id": o["id"], "kaynak": o["id"].rsplit("-", 1)[0], "araclar": o["tools"], "kullanici": k, "eylem": eylem}


def _ituperceptron(yol):
    import pyarrow.parquet as pq
    for i, r in enumerate(pq.read_table(yol).to_pylist()):
        m = r["messages"]
        sistem = m[0]["content"] if m[0]["role"] == "system" else ""
        araclar = sistem[sistem.rfind("<tools>") + 7:sistem.rfind("</tools>")] if "</tools>" in sistem else ""
        k = next((x["content"] for x in m if x["role"] == "user"), None)
        a = next((x["content"] for x in m if x["role"] == "assistant"), None)
        if k is None or a is None:
            continue
        yield {"id": f"itu-{i}", "kaynak": "itu", "araclar": araclar, "kullanici": k,
               "eylem": re.sub(r"<think>.*?</think>", "", a, flags=re.S).strip()}


SETLER = {"bilalabic": (_bilalabic, ROOT / "data/dis/bilalabic/train.jsonl"),
          "ituperceptron": (_ituperceptron, ROOT / "data/dis/ituperceptron/train.parquet")}


def payload(o):
    icerik = (f"SUNULAN ARAÇLAR:\n{o['araclar'][:6000]}\n\nKULLANICI:\n{o['kullanici'][:3000]}\n\n"
              f"ASİSTANIN İLK EYLEMİ:\n{o['eylem'][:3000]}\n\nÇıktı: {BICIM}")
    return {"model": MODEL, "temperature": 0, "max_tokens": 400, "thinking": False,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": SISTEM}, {"role": "user", "content": icerik}]}


def tara(ad, n, isci, key):
    fn, yol = SETLER[ad]
    hepsi = list(fn(yol))
    random.seed(29)
    orneklem = random.sample(hepsi, min(n, len(hepsi)))
    kayit = CIKTI / f"{ad}.jsonl"
    bitti = {json.loads(x)["id"] for x in open(kayit, encoding="utf-8")} if kayit.exists() else set()
    f = open(kayit, "a", encoding="utf-8")

    def tek(o):
        try:
            y = ayristir(chat(payload(o), key)["content"])
        except Exception as e:  # noqa: BLE001 — hata kaydedilmez, yeniden çalıştırmada tekrar denenir
            print(o["id"], repr(e)[:120])
            return
        f.write(json.dumps({"id": o["id"], "kaynak": o["kaynak"], "istem": ISTEM_SURUMU, "yargi": y}, ensure_ascii=False) + "\n")
        f.flush()
    with ThreadPoolExecutor(isci) as ex:
        list(ex.map(tek, [o for o in orneklem if o["id"] not in bitti]))
    f.close()
    return len(hepsi)


def ozet(ad, toplam):
    kayit = [json.loads(x) for x in open(CIKTI / f"{ad}.jsonl", encoding="utf-8")]
    satir = []
    for kaynak in sorted({k["kaynak"] for k in kayit}) + ["hepsi"]:
        ks = [k["yargi"] for k in kayit if kaynak in ("hepsi", k["kaynak"])]
        cagri = [y for y in ks if y.get("eylem") == "cagri"]
        eksikte_cagri = [y for y in cagri if y.get("eksik_zorunlu")]
        uyduran = [y for y in cagri if y.get("uydurulan")]
        yanlis = [y for y in ks if y.get("eylem") != y.get("dogru_eylem")]
        sayac = collections.Counter(f"{y.get('eylem')}→{y.get('dogru_eylem')}" for y in yanlis)
        yz = lambda a, b: f"%{100 * len(a) / max(1, len(b)):.1f} ({len(a)}/{len(b)})"
        satir.append(f"| {ad}/{kaynak} | {len(ks)} | {yz(cagri, ks)} | {yz(eksikte_cagri, cagri)} | {yz(uyduran, cagri)} | "
                     f"{yz(yanlis, ks)} | {', '.join(f'{k} {v}' for k, v in sayac.most_common(3))} |")
    return satir, toplam


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--n", type=int, default=1000)
    p.add_argument("--isci", type=int, default=4)
    p.add_argument("--set", nargs="*", default=list(SETLER))
    a = p.parse_args()
    CIKTI.mkdir(parents=True, exist_ok=True)
    key = get_key()
    metin = [f"# Dış veri uydurma taraması ({MODEL}, istem {ISTEM_SURUMU}; LLM etiketi, insan değil)", "",
             "Her örnekte ilk kullanıcı mesajı + ilk asistan eylemi. Rastgele örneklem (seed 29).", "",
             "| Set/kaynak | n | Çağrı oranı | Eksik zorunlu bilgiye rağmen çağrı | Uydurulan argümanlı çağrı | "
             "Yanlış eylem | En sık yanlış (eylem→doğru) |", "|---|---|---|---|---|---|---|"]
    for ad in a.set:
        toplam = tara(ad, a.n, a.isci, key)
        satir, _ = ozet(ad, toplam)
        metin += satir
    (CIKTI / "rapor.md").write_text("\n".join(metin) + "\n", encoding="utf-8")
    print("\n".join(metin))


if __name__ == "__main__":
    main()
