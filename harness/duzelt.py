"""Hata düzeltme dalgası (kume="v4_duzelt"): asistan bir çağrıyı yanlış yapar, harness şema hatası döner,
asistan hatayı okuyup doğru çağrıyı yapar.

Yanlış çağrıyı ve hata metnini kod üretir (tür: eksik zorunlu alan, bilinmeyen alan adı, yanlış tip, enum dışı
değer, var olmayan araç). Yanlış çağrı sırası `egitim_disi` ile işaretlenir: eğitimde kayba girmez
(scripts/egitim.py), yargıca "kasıtlı hatalı deneme" diye gösterilir. Öğrenilen yalnız hatadan sonraki düzeltme.
Doğru çağrılar iki kaynaktan: bizim 17 araç (kur_cagir_*: sonuç + son mesajla biter) ve çeşitlilik havuzu
(harness/cesit.py: çağrıda biter). Hata metni çalışma zamanı harness'ının ürettiğiyle aynı biçimde (harness/calisma.py).
"""
from harness.cesit import havuz, kur_cesit

TURLER = ["eksik", "alan_adi", "tip", "enum", "arac"]


def hata(kod: str, mesaj: str, **ek) -> dict:
    return {"ok": False, "error": {"code": kod, "message": mesaj, **ek}}


def _sahte_ad(rng, ad: str, var_olan: set[str]) -> str:
    adaylar = [ad + "s", "get_" + ad, ad.replace("_", ""), ad + "_v2", ad.rsplit("_", 1)[0] + "_info",
               ad.replace("create", "add"), ad.replace("search", "find"), ad.replace("list", "get")]
    adaylar = [x for x in adaylar if x != ad and x not in var_olan]
    return rng.choice(adaylar) if adaylar else ad + "_x"


def boz(rng, sema: dict, arg: dict, var_olan: set[str], turler=TURLER):
    """Doğru çağrıdan bir yanlış çağrı + harness hatası. Uygun tür yoksa None."""
    ad, p = sema["function"]["name"], sema["function"]["parameters"]
    ozellik, zorunlu = p.get("properties", {}), p.get("required", [])
    secenek = []
    if any(r in arg for r in zorunlu):
        secenek.append("eksik")
    if arg:
        secenek.append("alan_adi")
    if any(ozellik.get(k, {}).get("type") in ("integer", "number") and not isinstance(v, bool) for k, v in arg.items()):
        secenek.append("tip")
    if any("enum" in ozellik.get(k, {}) for k in arg):
        secenek.append("enum")
    secenek.append("arac")
    secenek = [s for s in secenek if s in turler]
    if not secenek:
        return None
    tur = rng.choice(secenek)
    yanlis = dict(arg)
    if tur == "eksik":
        alan = rng.choice([r for r in zorunlu if r in arg])
        del yanlis[alan]
        return tur, ad, yanlis, hata("missing_argument", f"Zorunlu alan eksik: '{alan}'.", field=alan)
    if tur == "alan_adi":
        alan = rng.choice(list(arg))
        yeni = rng.choice([alan + "_name", alan + "_value", alan.rstrip("s") + "s" if not alan.endswith("s") else alan[:-1],
                           alan.replace("_", "")])
        if yeni == alan or yeni in ozellik:
            yeni = alan + "_name"
        yanlis[yeni] = yanlis.pop(alan)
        return tur, ad, yanlis, hata("unexpected_argument", f"Bilinmeyen alan: '{yeni}'. Geçerli alanlar: "
                                                            f"{', '.join(ozellik)}.", field=yeni)
    if tur == "tip":
        alan = rng.choice([k for k, v in arg.items() if ozellik.get(k, {}).get("type") in ("integer", "number")])
        yanlis[alan] = str(arg[alan])
        return tur, ad, yanlis, hata("invalid_argument", f"'{alan}' alanı {ozellik[alan]['type']} olmalı; "
                                                         f"metin verildi.", field=alan)
    if tur == "enum":
        alan = rng.choice([k for k in arg if "enum" in ozellik.get(k, {})])
        izinli = ozellik[alan]["enum"]
        aday = [str(arg[alan]).upper(), str(arg[alan]).capitalize() + "_", "default", "diger"]
        yanlis[alan] = next((x for x in aday if x not in izinli), "x")
        return tur, ad, yanlis, hata("invalid_argument", f"'{alan}' şunlardan biri olmalı: {', '.join(map(str, izinli))}.",
                                     field=alan)
    sahte = _sahte_ad(rng, ad, var_olan)
    return tur, sahte, yanlis, hata("unknown_tool", f"Böyle bir araç yok: '{sahte}'.")


def kur_duzelt(k, kaynak: str):
    from harness import seeds
    from harness.tools import TOOLS, sema
    rng = k.rng
    if kaynak == "cesit":
        kur_cesit(k, "cagir")
    else:
        _, _, kurucu = rng.choice(seeds.KURUCULAR["cagir"])
        kurucu(k)
    i = next((j for j, a in enumerate(k.iskelet) if len(a.get("cagrilar", [])) == 1), None)
    if i is None:
        raise seeds.Gecersiz("tek çağrı yok")
    c = k.iskelet[i]["cagrilar"][0]
    sem = next(a for a in k.araclar_ozel if a["function"]["name"] == c["name"]) if k.araclar_ozel else sema(c["name"])
    var_olan = set(TOOLS) | {a["function"]["name"] for a in havuz()[1]}
    bozuk = boz(rng, sem, c["arguments"], var_olan)
    if bozuk is None:
        raise seeds.Gecersiz("bozulacak çağrı yok")
    tur, ad, yanlis, sonuc = bozuk
    # Eksik zorunlu alan, bilinmeyen alandan önce raporlanabilir.
    from harness.calisma import dogrula
    sonuc = dogrula({"function": {"name": ad, "arguments": yanlis}}, {c["name"]: sem})
    if not sonuc:
        raise seeds.Gecersiz("bozuk çağrı doğrulamadan geçti")
    k.hucre["duzelt"] = tur
    k.karar_alanlari["duzelt"] = tur
    k.iskelet[i:i] = [{"rol": "assistant", "cagrilar": [{"name": ad, "arguments": yanlis}], "egitim_disi": True},
                      {"rol": "tool", "name": ad, "sonuc": sonuc}]


DUZELT_KURUCULAR = {"cagir": [("-", "-", lambda k: kur_duzelt(k, "cesit")), ("-", "-", lambda k: kur_duzelt(k, "cesit")),
                              ("-", "-", lambda k: kur_duzelt(k, "bizim"))]}
DUZELT_AGIRLIK = {"cagir": 100}
