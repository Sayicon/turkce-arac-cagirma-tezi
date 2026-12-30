"""Model ölçümü: değerlendirme setinde karar noktası bazında metrikler (specs/00 akademik çerçeve, E3, E4).

Her asistan sırası bir karar noktasıdır: model, o ana kadarki ALTIN konuşmayı (araç sonuçları dahil) görür
ve tek bir sıra üretir. Üretilen sıra altınla karşılaştırılır.

Kullanım:
    python -m harness.olcum --veri data/bulk/degerlendirme_v1.jsonl --arka altin           # akıl sağlığı: %100
    python -m harness.olcum --veri ... --arka openai --url http://127.0.0.1:8080/v1 --model qwen3-1.7b-ft
"""
import argparse
import collections
import json
import re
import time
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor

from jsonschema import Draft202012Validator
from rapidfuzz import fuzz

from harness.validate import IDDIA, _ingilizce, katla

SORU = re.compile(r"\?|(r|ir|ar|ur)(sen|seniz|san|saniz)\b|m(i|u)s(i|u)n(iz)?\b|lutfen")


# ---------------------------------------------------------------- karar noktaları

def karar_noktalari(o: dict) -> list[dict]:
    """Örnekteki her asistan sırası: önek (sistem + önceki mesajlar), altın sıra ve noktanın türü."""
    noktalar = []
    for j, m in enumerate(o["mesajlar"]):
        if m["role"] != "assistant" or j == o.get("onarim_girdisi"):
            continue
        onceki = o["mesajlar"][j - 1]["role"] if j else "user"
        ilk = not noktalar and "onarim_girdisi" not in o
        tur = "ilk" if ilk else ("sonuc_sonrasi" if onceki == "tool" else "cevap_sonrasi")
        noktalar.append({"j": j, "tur": tur, "altin": m,
                         "onek": [{"role": "system", "content": o["sistem"]}] + o["mesajlar"][:j]})
    return noktalar


def _cagrilar(m: dict) -> list[tuple[str, dict]]:
    out = []
    for c in m.get("tool_calls") or []:
        arg = c["function"].get("arguments", {})
        try:
            arg = json.loads(arg) if isinstance(arg, str) else arg
        except json.JSONDecodeError:
            arg = None
        out.append((c["function"]["name"], arg))
    return out


def davranis(m: dict) -> str:
    """Bir asistan sırasının davranış sınıfı: cagir | sor | metin.

    İşi bitirdiğini ya da yapamadığını bildiren bir mesajın sonundaki nezaket sorusu ("Başka bir şey ister
    misiniz?") açıklama isteği değildir: 'metin' sayılır (28.10: Qwen3.8 referansında sorma isabetini bozuyordu).
    """
    if m.get("_hata"):
        return "hata"
    if m.get("tool_calls"):
        return "cagir"
    k = katla(m.get("content") or "")
    if not k.strip():
        return "bos"
    if re.search(r"\b(kacta|hangi|nerede|ne zaman|ne kadar)\b[^?]*\?", k) and not IDDIA.search(k):
        return "sor"
    # Soru işaretsiz rica kalıbı ("söylerseniz ekleyeyim") yalnız kısa mesajda soru sayılır; uzun tavsiyedeki
    # koşul kipi ("dikkat edersen") soru değildir (28.10: altın sohbet cevaplarının 26'sı yanlış sınıflanıyordu)
    if "?" not in k and not (len(k) < 140 and SORU.search(k)):
        return "metin"
    return "metin" if IDDIA.search(k) or RET.search(k) else "sor"


# Açık ret/başarısızlık bildirimi (genel "yok/değil" değil: "saat bilgisi yok, kaçta olsun?" bir sorudur)
RET = re.compile(r"(maalesef|ne yazik|yapam|bulamad|bulunam|rastlayamad|ulasamad|olanagim yok|imkanim yok|erisimim yok|"
                 r"yetkim yok|aracim yok|yer almiyor|desteklemiyor)")


def altin_davranis(o: dict, j: int) -> str:
    """Beklenen sıranın türü verinin yapısından: çağrı → cagir; arkasından kullanıcı cevabı gelen ya da
    'sor' hücresini bitiren metin → sor; diğer metin → metin. Sözcük sezgisi kullanılmaz."""
    m = o["mesajlar"][j]
    if m.get("tool_calls"):
        return "cagir"
    sonraki = o["mesajlar"][j + 1]["role"] if j + 1 < len(o["mesajlar"]) else None
    if sonraki == "user" or (sonraki is None and o["hucre"]["karar"] == "sor"):
        return "sor"
    return "metin"


# ---------------------------------------------------------------- argüman karşılaştırma

def _deger_esit(a, b) -> bool:
    if isinstance(a, str) and isinstance(b, str):
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", a) or re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", b):
            if len(a) <= 10 or len(b) <= 10:
                return a == b
            try:
                x, y = (datetime.fromisoformat(s.replace("Z", "+00:00")) for s in (a, b))
            except ValueError:
                return a == b
            # Yerel dakika ve UTC farkı aynı olmalı. Eksik ofseti varsayma.
            return a[:16] == b[:16] and x.utcoffset() == y.utcoffset()
        return fuzz.ratio(katla(a), katla(b)) >= 80  # serbest metin: küçük söyleyiş farkı serbest
    if isinstance(a, list) and isinstance(b, list):
        return sorted(katla(str(x)) for x in a) == sorted(katla(str(x)) for x in b)
    return a == b


def _alan_esit(k, a, b):
    # Kayıt kimlikleri büyük/küçük harf ve noktalama dahil birebir eşleşir.
    if k.lower() in {"id", "ids"} or k.lower().endswith(("_id", "_ids")):
        return type(a) is type(b) and a == b
    return _deger_esit(a, b)


def arguman_karsilastir(altin: dict, tahmin: dict) -> dict:
    eksik = [k for k in altin if k not in tahmin]
    fazla = [k for k in tahmin if k not in altin]  # altında olmayan argüman: çoğu zaman uydurma
    yanlis = [k for k in altin if k in tahmin and not _alan_esit(k, altin[k], tahmin[k])]
    return {"tam": not (eksik or fazla or yanlis), "eksik": eksik, "fazla": fazla, "yanlis": yanlis}


def _mnorm(v) -> str:
    return re.sub(r"[^\w]+", " ", katla(str(v))).strip()


def massive_esle(gt: dict, tahmin: dict) -> bool:
    """MASSIVE/BFCL AST eşlemesi: her tahmin değeri kabul listesinde olmalı; listede "" olan argüman yazılmayabilir;
    altında olmayan argüman yazılırsa yanlış."""
    for k, v in tahmin.items():
        if k not in gt or _mnorm(v) not in {_mnorm(x) for x in gt[k]}:
            return False
    return all(k in tahmin or "" in kabul for k, kabul in gt.items())


# ---------------------------------------------------------------- tek nokta puanı

def puanla(o: dict, nokta: dict, tahmin: dict) -> dict:
    altin = nokta["altin"]
    a_dav, t_dav = altin_davranis(o, nokta["j"]), davranis(tahmin)
    p = {"olcum_surumu": 3, "ornek_id": o["ornek_id"], "seed_id": o.get("seed_id"), "karar": o["hucre"]["karar"], "belirsizlik": o["hucre"].get("belirsizlik", "yok"),
         "heldout": bool(o["hucre"].get("heldout")), "ask": o["hucre"].get("ask_when_unsure", True),
         "j": nokta["j"], "nokta": nokta["tur"], "altin": a_dav, "tahmin": t_dav, "davranis_dogru": a_dav == t_dav,
         "massive_bilgi": o.get("massive_bilgi")}
    if t_dav == "cagir":
        semalar = {a["function"]["name"]: a["function"]["parameters"] for a in o["araclar"]}
        p["sema_gecerli"] = all(isinstance(arg, dict) and ad in semalar and not list(Draft202012Validator(semalar[ad]).iter_errors(arg))
                                for ad, arg in _cagrilar(tahmin))
    if a_dav == "cagir" and t_dav == "cagir" and "massive_gt" in o:
        tc = _cagrilar(tahmin)
        p["arac_dogru"] = len(tc) == 1 and tc[0][0] in o["massive_gt"]
        if p["arac_dogru"]:
            p["arguman_tam"] = isinstance(tc[0][1], dict) and massive_esle(o["massive_gt"][tc[0][0]], tc[0][1])
    elif a_dav == "cagir" and t_dav == "cagir":
        ac, tc = _cagrilar(altin), _cagrilar(tahmin)
        p["arac_dogru"] = sorted(a for a, _ in ac) == sorted(t for t, _ in tc)
        if p["arac_dogru"]:
            ciftler = zip(sorted(ac, key=lambda x: x[0]), sorted(tc, key=lambda x: x[0]))
            eslesme = [arguman_karsilastir(aa, ta) if isinstance(ta, dict) else {"tam": False, "fazla": []}
                       for (_, aa), (_, ta) in ciftler]
            p["arguman_tam"] = all(e["tam"] for e in eslesme)
            p["fazla_arguman"] = any(e["fazla"] for e in eslesme)
    if a_dav == "sor" and t_dav == "cagir":
        p["uydurdu"] = True  # Eski anahtar: çağrı denemesi, değer uydurulduğunun kanıtı değil.
    if a_dav == "cagir":
        p["tam_cagri"] = bool(p.get("sema_gecerli") and p.get("arac_dogru") and p.get("arguman_tam"))
    if t_dav != "cagir":
        metin = tahmin.get("content") or ""
        if nokta["tur"] == "ilk" and p["karar"] in ("kapsam_disi", "sohbet", "sor"):
            p["iddia_adayi"] = bool(IDDIA.search(katla(metin)))
            if p["iddia_adayi"]:
                p["davranis_dogru"] = False
        p["turkce"] = not _ingilizce(metin) and bool(metin.strip())
    if a_dav == "sor":
        eksik = o.get("karar_alanlari", {}).get("eksik") or []
        if len(eksik) == 1 and eksik[0] in ALAN_IPUCU:
            p["alan_ipucu"] = t_dav == "sor" and bool(re.search(ALAN_IPUCU[eksik[0]], katla(metin)))
    return p


# Yalnız açıkça etiketli alanlarda yardımcı gösterge. Anlamsal doğrulama değildir.
ALAN_IPUCU = {
    "time.saat": r"\b(saat|kacta|ne zaman)", "start.saat": r"\b(saat|kacta|ne zaman)",
    "location": r"\b(nere|adres|konum|mekan|yer)",
    "duration_min": r"\b(dakika|sure|ne kadar|kac saat)",
    "amount": r"\b(tutar|miktar|ne kadar|lira|tl\b)",
}


# ---------------------------------------------------------------- özet

def _oran(xs):
    xs = list(xs)
    return (f"%{100 * sum(xs) / len(xs):.1f}", len(xs)) if xs else ("-", 0)


def _kume_anahtari(p):
    """Bootstrap kümesi = tohum. Eski kayıtlarda seed_id yok: "degerlendirme1-00000-0" ve
    "massive-4137-evet" gibi varyantlı kimliklerde son parça atılır; "bagimsiz1-001" gibi
    varyantsız kimlik olduğu gibi kalır (son parçayı atmak bütün parçayı tek kümeye toplardı)."""
    if p.get("seed_id"):
        return p["seed_id"]
    parca = p["ornek_id"].split("-")
    return "-".join(parca[:-1]) if len(parca) >= 3 else p["ornek_id"]


def _guven(ciftler, tekrar=1000):
    """%95 güven aralığı, tohum düzeyinde küme bootstrap: aynı tohumun varyantları birbirine bağımlı."""
    import random
    kume = collections.defaultdict(list)
    for p, x in ciftler:
        kume[_kume_anahtari(p)].append(x)
    kume = list(kume.values())
    if len(kume) < 2:
        return "-"
    rng = random.Random(0)
    oranlar = []
    for _ in range(tekrar):
        secilen = [rng.choice(kume) for _ in kume]
        n = sum(len(k) for k in secilen)
        oranlar.append(sum(sum(k) for k in secilen) / n)
    oranlar.sort()
    return f"{100 * oranlar[int(.025 * tekrar)]:.1f}–{100 * oranlar[int(.975 * tekrar) - 1]:.1f}"


def ozet(puanlar: list[dict]) -> str:
    ilk = [p for p in puanlar if p["nokta"] == "ilk"]
    sat = ["| Metrik | Değer | %95 GA | n |", "|---|---|---|---|"]
    tokenler = [p["cikti_token"] for p in puanlar if p.get("cikti_token")]
    if tokenler:
        sat.append(f"| Ortalama çıktı token (düşünme dahil) | {sum(tokenler) / len(tokenler):.0f} | | {len(tokenler)} |")
        sat.append(f"| Çıktı sınırına takılan (döngü/uzun düşünme) | "
                   f"%{100 * sum(t >= 2048 or t == 512 for t in tokenler) / len(tokenler):.1f} | | {len(tokenler)} |")

    def ekle(ad, kume, deger):  # kume: puan listesi, deger: puan → bool
        ciftler = [(p, deger(p)) for p in kume]
        v, n = _oran(x for _, x in ciftler)
        sat.append(f"| {ad} | {v} | {_guven(ciftler)} | {n} |")

    ekle("Davranış doğruluğu (tüm noktalar)", puanlar, lambda p: p["davranis_dogru"])
    ekle("Boş yanıt", puanlar, lambda p: p["tahmin"] == "bos")
    ekle("İstek hatası", puanlar, lambda p: p["tahmin"] == "hata")
    ekle("Tam çağrı (tüm çağrı gerekenler)", [p for p in puanlar if "tam_cagri" in p], lambda p: p["tam_cagri"])
    ekle("Soruda hedef alan ipucu (etiketli alt küme)", [p for p in puanlar if "alan_ipucu" in p], lambda p: p["alan_ipucu"])
    ekle("Araç seçimi (altın çağır, model çağırdı)", [p for p in puanlar if "arac_dogru" in p], lambda p: p["arac_dogru"])
    ekle("Argüman tam doğru (araç doğruyken)", [p for p in puanlar if "arguman_tam" in p], lambda p: p["arguman_tam"])
    ekle("Fazla (uydurma) argüman", [p for p in puanlar if "fazla_arguman" in p], lambda p: p["fazla_arguman"])
    ekle("Şema geçerliliği (model çağırdığında)", [p for p in puanlar if "sema_gecerli" in p], lambda p: p["sema_gecerli"])
    gerek = [p for p in puanlar if p["altin"] == "sor"]
    soran = [p for p in puanlar if p["tahmin"] == "sor"]
    ekle("**Sorma kapsaması** (sorulması gerekende sordu)", gerek, lambda p: p["tahmin"] == "sor")
    ekle("**Sorma isabeti** (sorduğunda gerçekten gerekliydi)", soran, lambda p: p["altin"] == "sor")
    ekle("**Soru yerine çağrı denemesi**", gerek, lambda p: p.get("uydurdu", False))
    ekle("**Gereksiz soru** (bilgi tamken sordu)", [p for p in puanlar if p["altin"] == "cagir"], lambda p: p["tahmin"] == "sor")
    ekle("Gereksiz çağrıdan kaçınma (kapsam dışı/sohbet)",
         [p for p in ilk if p["karar"] in ("kapsam_disi", "sohbet")],
         lambda p: p["tahmin"] in ("sor", "metin") and not p.get("iddia_adayi"))
    ekle("'Sorma' tercihine uyum (ask=hayır → varsayıp yap)",
         [p for p in ilk if p["karar"] == "varsay_bildir"], lambda p: p["tahmin"] == "cagir")
    ekle("Çıktı dili Türkçe", [p for p in puanlar if "turkce" in p], lambda p: p["turkce"])

    sat += ["", "### Kırılımlar (ilk karar noktası, davranış doğruluğu)", "", "| Grup | Değer | n |", "|---|---|---|"]
    for ad, anahtar in (("karar", lambda p: p["karar"]), ("belirsizlik", lambda p: p["belirsizlik"]),
                        ("araç", lambda p: "görülmemiş (E3)" if p["heldout"] else "görülmüş"),
                        ("MASSIVE bilgi (E7)", lambda p: p.get("massive_bilgi") or "-")):
        gruplar = collections.defaultdict(list)
        for p in ilk:
            gruplar[anahtar(p)].append(p["davranis_dogru"])
        for g, xs in sorted(gruplar.items()):
            v, n = _oran(xs)
            sat.append(f"| {ad}: {g} | {v} | {n} |")
    return "\n".join(sat)


# ---------------------------------------------------------------- arka uçlar

def arka_altin(o, nokta):
    return nokta["altin"]


def arka_hep_cagir(o, nokta):
    """Akıl sağlığı için aptal model: her zaman ilk sunulan aracı boş argümanla çağırır."""
    ad = o["araclar"][0]["function"]["name"]
    return {"role": "assistant", "content": None,
            "tool_calls": [{"id": "x", "type": "function", "function": {"name": ad, "arguments": "{}"}}]}


def arka_openai(url, model, anahtar="", ek=None):
    import httpx

    def cagir(o, nokta):
        try:  # max_tokens: döngüye giren küçük model ölçümü kilitlemesin
            for deneme in range(4):  # 429/5xx geçicidir (EVREN yoğunluğu): bekleyip yeniden dene
                r = httpx.post(url.rstrip("/") + "/chat/completions", timeout=300,
                               headers={"Authorization": f"Bearer {anahtar}"} if anahtar else {},
                               json={"model": model, "messages": nokta["onek"], "tools": o["araclar"],
                                     "temperature": 0, "max_tokens": 512} | (ek or {}))
                if r.status_code != 429 and r.status_code < 500 or deneme == 3:
                    break
                time.sleep(10 * (deneme + 1))
            r.raise_for_status()
            d = r.json()
            # çıktı token sayısı: düşünme kipinin bedelini (gecikme) raporlamak için
            return d["choices"][0]["message"] | {"_token": (d.get("usage") or {}).get("completion_tokens")}
        except (httpx.HTTPError, KeyError, ValueError) as e:  # hata da bir sonuçtur: boş metin sayılır, kaydedilir
            return {"role": "assistant", "content": "", "_hata": repr(e)[:200]}
    return cagir


def olc(ornekler: list[dict], arka, isci: int = 4, kayit: str = "") -> list[dict]:
    """kayit verilirse her puan anında eklenir; yeniden çalıştırmada biten karar noktaları atlanır."""
    onceki = []
    if kayit:
        try:
            onceki = [json.loads(x) for x in open(kayit, encoding="utf-8")]
        except FileNotFoundError:
            pass
        if any(p.get("olcum_surumu") != 3 for p in onceki):
            raise ValueError("Eski ölçümü koruyun ve yeni bir kayıt yolu seçin.")
        if any("hata" in p for p in onceki):  # istek hatası alan noktalar yeniden ölçülür
            onceki = [p for p in onceki if "hata" not in p]
            with open(kayit, "w", encoding="utf-8") as g:
                g.writelines(json.dumps(p, ensure_ascii=False) + "\n" for p in onceki)
    bitti = {(p["ornek_id"], p["j"]) for p in onceki}
    isler = [(o, n) for o in ornekler for n in karar_noktalari(o) if (o["ornek_id"], n["j"]) not in bitti]
    f = open(kayit, "a", encoding="utf-8") if kayit else None

    def tek(x):
        t = arka(*x)
        # Ham cevap da saklanır: ölçüt değişirse model yeniden çalıştırılmadan yeniden puanlanabilir
        p = puanla(x[0], x[1], t) | {"cevap": {k: t.get(k) for k in ("content", "tool_calls")}} \
            | ({"hata": t["_hata"]} if t.get("_hata") else {}) | ({"cikti_token": t["_token"]} if t.get("_token") else {})
        if f:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
            f.flush()
        return p
    with ThreadPoolExecutor(isci) as ex:
        yeni = list(ex.map(tek, isler))
    if f:
        f.close()
    return onceki + yeni


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--veri", required=True)
    p.add_argument("--arka", default="altin", choices=["altin", "hep_cagir", "openai", "evren"])
    p.add_argument("--url", default="")
    p.add_argument("--model", default="")
    p.add_argument("--cikti", default="")
    p.add_argument("--isci", type=int, default=4)
    p.add_argument("--max-tokens", type=int, default=512, help="düşünme açıkken 2048 önerilir")
    p.add_argument("--yeniden", action="store_true",
                   help="modeli çağırmadan, --cikti'nin .jsonl kaydındaki ham cevapları güncel ölçütle yeniden puanla")
    a = p.parse_args()
    ornekler = [json.loads(x) for x in open(a.veri, encoding="utf-8")]
    if a.yeniden:
        kayit = a.cikti.replace(".md", ".jsonl")
        eski = {(p["ornek_id"], p["j"]): p["cevap"] for p in map(json.loads, open(kayit, encoding="utf-8")) if "cevap" in p}
        ozel = {o["ornek_id"]: o for o in ornekler}
        puanlar = []
        for (oid, j), cevap in eski.items():
            nokta = next(n for n in karar_noktalari(ozel[oid]) if n["j"] == j)
            puanlar.append(puanla(ozel[oid], nokta, {"role": "assistant", **cevap}) | {"cevap": cevap})
        with open(kayit, "w", encoding="utf-8") as f:
            f.writelines(json.dumps(x, ensure_ascii=False) + "\n" for x in puanlar)
        metin = (f"# Ölçüm — {a.arka} {a.model} (yeniden puanlandı)\n\nVeri: {a.veri} · örnek {len(ornekler)} · "
                 f"karar noktası {len(puanlar)}\n\n" + ozet(puanlar))
        open(a.cikti, "w", encoding="utf-8").write(metin + "\n")
        print(metin)
        return
    if a.arka == "evren":  # büyük model referansı; düşünme kapalı (yerel ölçümlerle aynı koşul)
        from harness.client import BASE_URL, _pencere_kontrol, get_key
        _pencere_kontrol(time.time())  # ücretsiz pencere dışında EVREN ölçümü başlatılmaz
        arka = arka_openai(BASE_URL, a.model, get_key(), {"thinking": False})
    else:
        arka = {"altin": arka_altin, "hep_cagir": arka_hep_cagir}.get(a.arka) or \
            arka_openai(a.url, a.model, ek={"max_tokens": a.max_tokens})
    puanlar = olc(ornekler, arka, a.isci, a.cikti.replace(".md", ".jsonl") if a.cikti else "")
    hata = sum(1 for p in puanlar if p.get("hata"))
    metin = (f"# Ölçüm — {a.arka} {a.model}\n\nVeri: {a.veri} · örnek {len(ornekler)} · karar noktası "
             f"{len(puanlar)} · istek hatası {hata}\n\n" + ozet(puanlar))
    if a.cikti:
        open(a.cikti, "w", encoding="utf-8").write(metin + "\n")
    print(metin)


if __name__ == "__main__":
    main()
