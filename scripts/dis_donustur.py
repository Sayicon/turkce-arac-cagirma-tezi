"""Hazır Türkçe araç çağırma setlerini bizim SFT biçimine çevirir (disa_aktar.sft ile aynı şema).

Çıktı satırı: {"id", "kaynak", "messages": [...], "tools": [{"type": "function", "function": {...}}]}
- asistan: content (metin), tool_calls [{id, type, function: {name, arguments: dict}}], reasoning_content (düşünce)
- araç: {"role": "tool", "tool_call_id", "name", "content"}
Bozuk örnekler atılır (nedeni sayılır): ayrıştırılamayan çağrı, sunulmayan araç, çağrı/sonuç sayısı uyuşmazlığı,
Latin/Türkçe dışı yazı (ituperceptron'da Devanagari/Çince sızıntılar), boş asistan sırası.

Kullanım: .venv/Scripts/python -X utf8 scripts/dis_donustur.py [--limit N]
Çıktı: data/bulk/dis_bilalabic.jsonl, data/bulk/dis_itu.jsonl (git dışı) + data/dis_rapor.md
"""
import argparse
import collections
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
import sys  # noqa: E402
sys.path.insert(0, str(ROOT))
TUR = {"dict": "object", "str": "string", "int": "integer", "float": "number", "bool": "boolean", "list": "array",
       "string": "string", "integer": "integer", "number": "number", "boolean": "boolean", "array": "array",
       "object": "object"}
YABANCI_YAZI = re.compile(r"[ऀ-ॿ؀-ۿ一-鿿぀-ヿЀ-ӿ가-힯]")
PARCA = re.compile(r"<(think|tool_call|tool_response|answer)>(.*?)(?:</\1>|$)", re.S)


class Bozuk(Exception):
    pass


def _tur(t):
    """Gevşek tür adlarını JSON Schema'ya çevirir ("str, optional" → string)."""
    t = str(t).split(",")[0].strip().lower()
    return TUR.get(t, "string")


def _sema(p):
    """ituperceptron/xLAM araç parametreleri → JSON Schema (object)."""
    p = dict(p or {})
    ozellik = {}
    for ad, s in (p.get("properties") or {}).items():
        s = dict(s) if isinstance(s, dict) else {"description": str(s)}
        s["type"] = _tur(s.get("type", "string"))
        ozellik[ad] = s
    sema = {"type": "object", "properties": ozellik}
    if isinstance(p.get("required"), list):
        sema["required"] = [r for r in p["required"] if r in ozellik]
    return sema


def _arac(a):
    a = a.get("function", a)  # {'type': 'function', 'function': {...}} sarmalayıcısı
    return {"type": "function", "function": {"name": a["name"], "description": a.get("description", ""),
                                             "parameters": _sema(a.get("parameters"))}}


def _liste(metin):
    """Araç listesi: JSON, değilse Python literal (ituperceptron'da tek tırnaklı listeler var)."""
    import ast
    try:
        return json.loads(metin)
    except json.JSONDecodeError:
        try:
            return ast.literal_eval(metin.strip())
        except (ValueError, SyntaxError) as e:
            raise Bozuk("arac_json") from e


def _cagri(i, ad, arg):
    if isinstance(arg, str):
        try:
            arg = json.loads(arg) if arg.strip() else {}
        except json.JSONDecodeError as e:
            raise Bozuk("arguman_json") from e
    if not isinstance(arg, dict):
        raise Bozuk("arguman_json")
    return {"id": f"c{i}", "type": "function", "function": {"name": ad, "arguments": arg}}


def _sonucsuz_turlari_at(o):
    """Çağrıdan sonra sonuç gelmeden konuşulan turu (kullanıcı mesajından sonrakine kadar) çıkarır = araç sonucunu
    uydurmak, öğretmek istemediğimiz davranış. ituperceptron'un çok turlu örneklerinde ilk turun sonucu sistematik
    olarak eksik; turlar çoğunlukla bağımsız sorular olduğu için geçerli turlar tutulur."""
    msj = o["messages"]
    bas = [i for i, m in enumerate(msj) if m["role"] == "user"] + [len(msj)]
    tut = msj[:bas[0]]
    for a, b in zip(bas, bas[1:]):
        tur = msj[a:b]
        if any(m.get("tool_calls") and j + 1 < len(tur) and tur[j + 1]["role"] != "tool" for j, m in enumerate(tur)):
            o["atilan_tur"] = o.get("atilan_tur", 0) + 1
            continue
        tut += tur
    if not any(m["role"] == "user" for m in tut):
        raise Bozuk("sonucsuz_cagri")
    o["messages"] = tut
    return o


def _kontrol(o):
    from harness.validate import _ingilizce
    o = _sonucsuz_turlari_at(o)
    adlar = {t["function"]["name"] for t in o["tools"]}
    bekleyen = []
    for i, m in enumerate(o["messages"]):
        if YABANCI_YAZI.search((m.get("content") or "") + (m.get("reasoning_content") or "")):
            raise Bozuk("yabanci_yazi")
        if m["role"] == "assistant":
            if not (m.get("content") or "").strip() and not m.get("tool_calls"):
                raise Bozuk("bos_asistan")
            if m.get("content") and _ingilizce(m["content"]):
                raise Bozuk("ingilizce_cevap")
            for c in m.get("tool_calls") or []:
                if c["function"]["name"] not in adlar:
                    raise Bozuk("sunulmayan_arac")
            bekleyen = [c["id"] for c in m.get("tool_calls") or []]
        elif m["role"] == "tool":
            if m["tool_call_id"] not in bekleyen:
                raise Bozuk("sonuc_cagri_uyusmuyor")
    if o["messages"][-1]["role"] != "assistant":
        raise Bozuk("asistanla_bitmiyor")
    return o


def bilalabic(satir):
    o = json.loads(satir)
    araclar = [_arac(a) for a in json.loads(o["tools"])] if o.get("tools") else []
    msj, n = [], 0
    for m in o["messages"]:
        if m["role"] in ("system", "user"):
            msj.append({"role": m["role"], "content": m["content"] or ""})
        elif m["role"] == "assistant":
            yeni = {"role": "assistant", "content": m.get("content") or ""}
            if m.get("thinking"):
                yeni["reasoning_content"] = m["thinking"]
            if m.get("tool_calls"):
                yeni["tool_calls"] = []
                for c in m["tool_calls"]:
                    n += 1
                    yeni["tool_calls"].append(_cagri(n, c["function"]["name"], c["function"]["arguments"]))
            msj.append(yeni)
        elif m["role"] == "tool":
            onceki = next(x for x in reversed(msj) if x["role"] == "assistant")
            cagrilar = onceki.get("tool_calls") or []
            sira = sum(1 for x in msj[msj.index(onceki):] if x["role"] == "tool")
            if sira >= len(cagrilar):
                raise Bozuk("sonuc_cagri_uyusmuyor")
            msj.append({"role": "tool", "tool_call_id": cagrilar[sira]["id"],
                        "name": cagrilar[sira]["function"]["name"], "content": m["content"] or ""})
    return _kontrol({"id": o["id"], "kaynak": "bilalabic/" + o["id"].rsplit("-", 1)[0], "messages": msj,
                     "tools": araclar})


def itu(i, satir):
    m0 = satir["messages"]
    sistem = m0[0]["content"] if m0[0]["role"] == "system" else ""
    if "Jupyter" in sistem or "jupyter" in sistem:
        raise Bozuk("jupyter_ajani")  # veri bilimi kod ajanı: alan dışı, çok uzun (bilerek dışarıda)
    if "</tools>" not in sistem:
        raise Bozuk("arac_listesi_yok")
    bas = sistem.rfind("<tools>")
    try:
        araclar = [_arac(a) for a in _liste(sistem[bas + 7:sistem.rfind("</tools>")])]
    except (KeyError, TypeError, AttributeError) as e:
        raise Bozuk("arac_json") from e
    # Araç listesinin hemen öncesindeki kalıp cümlesi de atılır; şablon araçları kendisi ekler
    yonerge = sistem[:sistem.rfind("Kullanılabilir araçlar şunlardır")] if "Kullanılabilir araçlar şunlardır" in sistem \
        else sistem[:bas]
    msj = [{"role": "system", "content": yonerge.strip()}]
    asistan, n = None, 0

    def kapat():
        nonlocal asistan
        if asistan is not None:
            msj.append(asistan)
            asistan = None

    def acik():
        nonlocal asistan
        if asistan is None:
            asistan = {"role": "assistant", "content": ""}
        return asistan

    for m in m0[1:]:
        if m["role"] == "user":
            kapat()
            msj.append({"role": "user", "content": m["content"]})
            continue
        metin = m["content"] or ""
        konum = 0
        for p in list(PARCA.finditer(metin)) + [None]:
            duz = metin[konum:p.start() if p else len(metin)].replace("</think>", "").strip()
            if duz:
                a = acik()
                a["content"] = (a["content"] + "\n" + duz).strip()
            if p is None:
                break
            konum = p.end()
            tur, ic = p.group(1), p.group(2).strip()
            if tur == "think":
                a = acik()
                if a.get("tool_calls") or a["content"]:  # düşünce yeni bir asistan sırası başlatır
                    kapat()
                    a = acik()
                a["reasoning_content"] = (a.get("reasoning_content", "") + "\n" + ic).strip()
            elif tur == "tool_call":
                try:
                    c = json.loads(ic)
                except json.JSONDecodeError as e:
                    raise Bozuk("cagri_json") from e
                n += 1
                acik().setdefault("tool_calls", []).append(_cagri(n, c["name"], c.get("arguments", {})))
            elif tur == "tool_response":
                onceki = asistan
                kapat()
                cagrilar = (onceki or {}).get("tool_calls") or []
                if not cagrilar:
                    raise Bozuk("sonuc_cagri_uyusmuyor")
                # tek <tool_response> bloğu çoğu zaman son çağrıya ait; çok çağrıda sırayla eşle
                sira = sum(1 for x in msj if x["role"] == "tool" and x["tool_call_id"] in {c["id"] for c in cagrilar})
                if sira >= len(cagrilar):
                    raise Bozuk("sonuc_cagri_uyusmuyor")
                try:  # bazı sonuçlar {"tool_call_id", "name", "content"} ile sarılmış
                    sarili = json.loads(ic)
                    ic = sarili["content"] if isinstance(sarili, dict) and "content" in sarili else ic
                except json.JSONDecodeError:
                    pass
                msj.append({"role": "tool", "tool_call_id": cagrilar[sira]["id"],
                            "name": cagrilar[sira]["function"]["name"], "content": str(ic)})
            elif tur == "answer":
                a = acik()
                a["content"] = (a["content"] + "\n" + ic).strip()
    kapat()
    return _kontrol({"id": f"itu-{i}", "kaynak": "itu", "messages": msj, "tools": araclar})


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--limit", type=int, default=0, help="her setten en çok N örnek (geliştirme için)")
    a = p.parse_args()
    rapor = ["# Hazır setlerin dönüşümü", "", "| Set | Okunan | Yazılan | Atılan (neden: sayı) |", "|---|---|---|---|"]

    def yaz(ad, uretec, cikti):
        okunan, yazilan, neden = 0, 0, collections.Counter()
        with open(cikti, "w", encoding="utf-8") as f:
            for x in uretec:
                okunan += 1
                try:
                    o = x()
                except (Bozuk, KeyError, TypeError, StopIteration, ValueError) as e:
                    neden[e.args[0] if isinstance(e, Bozuk) else type(e).__name__] += 1
                    continue
                f.write(json.dumps(o, ensure_ascii=False) + "\n")
                yazilan += 1
                if a.limit and okunan >= a.limit:
                    break
        rapor.append(f"| {ad} | {okunan} | {yazilan} | {', '.join(f'{k}: {v}' for k, v in neden.most_common())} |")

    bulk = ROOT / "data" / "bulk"
    with open(ROOT / "data/dis/bilalabic/train.jsonl", encoding="utf-8") as f:
        yaz("bilalabic", ((lambda s=s: bilalabic(s)) for s in f), bulk / "dis_bilalabic.jsonl")

    import pyarrow.parquet as pq

    def itu_satirlari():
        i = 0
        for parti in pq.ParquetFile(ROOT / "data/dis/ituperceptron/train.parquet").iter_batches(batch_size=2000):
            for r in parti.to_pylist():
                yield (lambda i=i, r=r: itu(i, r))
                i += 1
    yaz("ituperceptron", itu_satirlari(), bulk / "dis_itu.jsonl")
    (ROOT / "data/dis_rapor.md").write_text("\n".join(rapor) + "\n", encoding="utf-8")
    print("\n".join(rapor))


if __name__ == "__main__":
    main()
