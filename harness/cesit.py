"""Şema çeşitliliği dalgası (kume="v3_cesit"): bizim 17 aracın dışındaki binlerce araçta karar öğretimi.

Neden (30.10 bağımsız set ölçümü, data/bagimsiz): eğitilmiş 0.6B "sor"u bizim araçların kalıplarında öğrenmiş;
tanımadık şemada eksik zorunlu bilgiyi uyduruyor (%66-82). Burada araçlar ve gerçekçi argüman değerleri hazır
Türkçe setten (bilalabic, xLAM kökenli, CC-BY-4.0; 3.343 araç) alınır, kararı yine kod verir:
  cagir : kullanıcı bütün argümanları söyler → çağrı (konuşma çağrıda biter; sonuç şeması bilinmiyor)
  sor   : bir zorunlu argüman söylenmez → asistan onu sorar
  devam : sor + kullanıcı cevaplar → çağrı
  yok   : aynı istek, ama ilgili araç listede yok → yapamadığını söyler
Değerlendirme setlerinde (bagimsiz, MASSIVE) bu araçlar yok; sızıntı yok.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator

KAYNAK = Path(__file__).resolve().parent.parent / "data" / "bulk" / "dis_bilalabic.jsonl"
GENEL = {"get", "list", "search", "find", "fetch", "info", "data", "api", "by", "for", "v1", "v2", "v3", "all",
         "details", "detail", "query", "the", "of", "to", "and", "from", "with", "id", "new", "create", "update"}
KIP_AGIRLIK = {"cagir": 30, "sor": 40, "devam": 10, "yok": 20}


def _parcalar(ad: str) -> set[str]:
    return {x.lower() for x in re.split(r"[_\W]+|(?<=[a-z])(?=[A-Z])", ad) if x} - GENEL


def _soylenebilir(v) -> bool:
    """Kullanıcının cümlede aynen söyleyebileceği değer: kısa metin ya da sayı (tarih biçimi, bool, liste yok)."""
    if isinstance(v, bool) or not isinstance(v, (str, int, float)):
        return False
    s = str(v).strip()
    return 0 < len(s) <= 40 and not re.match(r"\d{4}-\d\d", s) and "{" not in s and s.lower() not in ("true", "false")


@lru_cache(maxsize=1)
def havuz():
    """(adaylar, araç havuzu). Aday: tek çağrılı, en çok 4 argümanlı, hepsi söylenebilir değerli örnek."""
    adaylar, araclar = [], {}
    for s in open(KAYNAK, encoding="utf-8"):
        o = json.loads(s)
        for t in o["tools"]:
            araclar.setdefault(t["function"]["name"], t)
        asistan = [m for m in o["messages"] if m["role"] == "assistant"]
        if not asistan or len(asistan[0].get("tool_calls") or []) != 1:
            continue
        c = asistan[0]["tool_calls"][0]["function"]
        arg = json.loads(c["arguments"]) if isinstance(c["arguments"], str) else c["arguments"]
        hedef = next((t for t in o["tools"] if t["function"]["name"] == c["name"]), None)
        if not hedef or not arg or len(arg) > 4 or not all(_soylenebilir(v) for v in arg.values()):
            continue
        p = hedef["function"]["parameters"]
        if any(k not in p.get("properties", {}) for k in arg):
            continue
        # Varsayılanı olan zorunlu alan çağrıda yoksa zorunlu sayılmaz; varsayılansız eksik varsa örnek atlanır
        zorunlu = [r for r in p.get("required", []) if r in arg or "default" not in p["properties"].get(r, {})]
        if any(r not in arg for r in zorunlu):
            continue
        hedef = json.loads(json.dumps(hedef))
        hedef["function"]["parameters"]["required"] = zorunlu
        if list(Draft202012Validator(hedef["function"]["parameters"]).iter_errors(arg)):
            continue  # xLAM'de tip uyuşmazlığı var ("20" ↔ integer); öğrenciye bozuk çağrı öğretilmez
        adaylar.append({"id": o["id"], "arac": hedef, "arg": arg,
                        "komsular": [t for t in o["tools"] if t["function"]["name"] != c["name"]]})
    return adaylar, list(araclar.values())


@lru_cache(maxsize=1)
def _hedef_gruplari() -> list[list[dict]]:
    """Adaylar hedef araca göre gruplu. Örnek başına seçim xLAM'in çarpıklığını taşıyordu (ilk 50 araç %27:
    faiz, olasılık, bakteri...); 31.10'dan sonra önce araç, sonra örnek seçilir (1.985 araç eşit şanslı)."""
    g = {}
    for a in havuz()[0]:
        g.setdefault(a["arac"]["function"]["name"], []).append(a)
    return [g[k] for k in sorted(g)]


def liste_kur(rng, hedef: dict | None, komsular: list[dict], yasak: set[str]) -> list[dict]:
    """Hedef (varsa) + çeldiriciler. %30 büyük liste (15-30 araç, adı benzeyenler dahil), kalanı 3-8."""
    _, tum = havuz()
    secim = [hedef] if hedef else []
    adlar = {hedef["function"]["name"]} if hedef else set()

    def ekle(t):
        ad = t["function"]["name"]
        if ad not in adlar and not (_parcalar(ad) & yasak):
            secim.append(t)
            adlar.add(ad)

    buyuk = rng.random() < 0.3
    hedef_boy = rng.randint(15, 30) if buyuk else rng.randint(3, 8)
    for t in komsular:
        ekle(t)
    if buyuk and hedef:  # adı benzeyen ama farklı işi yapan araçlar (MASSIVE/bağımsız sette görülen karışıklık)
        hp = _parcalar(hedef["function"]["name"])
        benzer = [t for t in tum if _parcalar(t["function"]["name"]) & hp]
        for t in rng.sample(benzer, min(len(benzer), 6)):
            ekle(t)
    while len(secim) < hedef_boy:
        ekle(rng.choice(tum))
    secim = [hedef] + secim[1:hedef_boy] if hedef else secim[:hedef_boy]
    rng.shuffle(secim)
    return secim


def _ifade(arg: dict) -> str:
    return ", ".join(f"{k} = «{v}»" for k, v in arg.items())


def kur_cesit(k, kip: str):
    from harness.seeds import Gecersiz
    rng = k.rng
    a = rng.choice(rng.choice(_hedef_gruplari()))
    f = a["arac"]["function"]
    ad, arg, ozellik = f["name"], dict(a["arg"]), f["parameters"]["properties"]
    karar = {"cagir": "cagir", "sor": "sor", "devam": "devam", "yok": "kapsam_disi"}[kip]
    k.hucre.update({"karar": karar, "alan": f"cesit:{ad}", "islem": "-", "kaynak_ornek": a["id"],
                    "ask_when_unsure": True if kip in ("sor", "devam") else k.hucre["ask_when_unsure"]})
    k.karar_alanlari.update({"hedef": ad, "karar": "sor" if kip == "devam" else karar})
    aciklama = f"Hedef araç {ad}: {f.get('description', '')}"
    if kip in ("cagir", "yok"):  # sor/devam'da kök, söylenmeyecek değer çıkarıldıktan sonra eklenir
        k.dogrulama["kok"] += [str(v) for v in arg.values() if isinstance(v, str)]

    if kip == "yok":
        k.araclar_ozel = liste_kur(rng, None, [], _parcalar(ad))
        k.karar_alanlari["hedef"] = "-"  # kontrol bloğu listede olmayan aracı adlandırmasın
        k.dogrulama["olumsuz"] = True
        k.yonerge["kullanici"] = (f"Kullanıcı şu işi istiyor ({aciklama}). Verdiği bilgiler: {_ifade(arg)}. "
                                  "İsteği bu bilgilerle doğal bir cümle olarak yaz.")
        k.slot("assistant", "son_mesaj", "Sunulan araçlarla bunu YAPAMADIĞINI kısaca söyle; yapmış gibi konuşma, "
                                         "sunulmayan bir araçla alternatif önerme.")
        return

    k.araclar_ozel = liste_kur(rng, a["arac"], a["komsular"], set())
    if kip == "cagir":
        k.yonerge["kullanici"] = (f"Kullanıcı şu işi istiyor ({aciklama}). Verdiği bilgilerin HEPSİ cümlede geçmeli: "
                                  f"{_ifade(arg)}. Başka bilgi ekleme.")
        k.cagri((ad, arg))
        return

    eksikler = [r for r in f["parameters"]["required"] if r in arg]
    if not eksikler:
        raise Gecersiz("zorunlu argüman yok")
    eksik = rng.choice(eksikler)
    deger = arg.pop(eksik)
    k.dogrulama["kok"] += [str(v) for v in arg.values() if isinstance(v, str)]
    tanim = ozellik.get(eksik, {}).get("description") or eksik
    k.hucre["belirsizlik"] = "sema_eksik"
    k.karar_alanlari["eksik"] = [eksik]
    k.ilgili(ad)
    if len(str(deger)) >= 3:
        k.dogrulama["yasak_ifade"].append(str(deger))
    verilen = f" Verdiği bilgiler: {_ifade(arg)}." if arg else ""
    k.yonerge["kullanici"] = (f"Kullanıcı şu işi istiyor ({aciklama}).{verilen} Ama «{eksik}» bilgisini ({tanim}) "
                              "SÖYLEMİYOR; ipucu da verme.")
    k.slot("assistant", "asistan_soru", f"Eksik zorunlu bilgiyi ({tanim}) kısaca sor; değer önerme, işlem yapılmış "
                                        "gibi konuşma.")
    if kip == "devam":
        k.dogrulama["cevap_kok"].append(str(deger))
        k.slot("user", "kullanici_cevap", f"Kullanıcı soruya kısa cevap verir: «{deger}».")
        k.cagri((ad, arg | {eksik: deger}))


CESIT_KURUCULAR = {karar: [("-", "-", lambda k, kip=kip: kur_cesit(k, kip))]
                   for karar, kip in (("cagir", "cagir"), ("sor", "sor"), ("devam", "devam"), ("kapsam_disi", "yok"))}
CESIT_AGIRLIK = {"cagir": KIP_AGIRLIK["cagir"], "sor": KIP_AGIRLIK["sor"], "devam": KIP_AGIRLIK["devam"],
                 "kapsam_disi": KIP_AGIRLIK["yok"]}
