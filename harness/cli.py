"""Komut satırı: tohumla → üret → doğrula → raporla.

Kullanım:
    python -m harness.cli uret --run p0 --n 40 --workers 12
    python -m harness.cli tohum --run p0 --n 40      # yalnız tohum, API'siz
    python -m harness.cli dogrula --run p0           # ham yanıtları API'siz yeniden doğrula
    python -m harness.cli yargila --run p0 [--laya]  # kabul edilenleri yargıçla değerlendir
"""
import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from rapidfuzz import fuzz

NL = chr(10)

from harness import generate, judge, openrouter, report, validate
from harness.client import ROOT, EvrenHata, chat, get_key, karar
from harness.seeds import KUMELER, tohumlar


def _saglayici_bagla(saglayici: str, butce_usd: float, provider_order: list[str] | None = None):
    if saglayici == "openrouter":
        butce = openrouter.ButceTakipci(butce_usd)
        key = openrouter.get_key()
        return (
            (lambda p, k: openrouter.chat(p, k, butce=butce, provider_order=provider_order)),
            key,
            openrouter.OpenRouterHata,
            butce,
        )
    return chat, get_key(), EvrenHata, None


def _isle(t: dict, model: str, key: str, ham_dizin: Path, deneme: int = 2,
          chat_fn=chat, hata_tur=EvrenHata):
    """Bir tohum: öğretmen çağrısı (+ ayrıştırma hatasında bir tekrar) → örnekler + kontrol."""
    cagrilar = []
    for i in range(deneme):
        onceki = ham_dizin / f"{t['seed_id']}-{i}.json"
        if onceki.exists():  # kesilen parçayı yeniden çalıştırınca aynı tohum için yeniden istek atma
            r = json.loads(onceki.read_text(encoding="utf-8"))
            try:
                cikti = generate.ayristir(r["content"])
            except (json.JSONDecodeError, TypeError):
                continue
            uretim = {"ogretmen": model, "istem_surumu": generate.ISTEM_SURUMU, "dusunme": False,
                      "usage": r["usage"], "zaman": "onceki"}
            kontrol = validate.kontrol(t, cikti)
            try:
                return generate.ornekler(t, cikti, uretim), kontrol, cagrilar
            except (KeyError, TypeError):
                kontrol["genel"].append("birlestirme")
                return [], kontrol, cagrilar
        try:
            r = chat_fn(generate.payload(t, model), key)
        except openrouter.ButceAsildi as e:
            cagrilar.append({"seed_id": t["seed_id"], "hata": str(e)})
            break
        except hata_tur as e:
            cagrilar.append({"seed_id": t["seed_id"], "hata": str(e)})
            continue
        kayit = {"seed_id": t["seed_id"], "usage": r["usage"], "headers": r["headers"],
                 "elapsed_s": r["elapsed_s"], "finish_reason": r["finish_reason"]}
        if "cost_usd" in r:
            kayit["cost_usd"] = r["cost_usd"]
            kayit["provider"] = r.get("provider")
            kayit["model_served"] = r.get("model_served")
        cagrilar.append(kayit)
        (ham_dizin / f"{t['seed_id']}-{i}.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        try:
            cikti = generate.ayristir(r["content"])
        except (json.JSONDecodeError, TypeError):
            continue
        uretim = {"ogretmen": model, "istem_surumu": generate.ISTEM_SURUMU, "dusunme": False,
                  "usage": r["usage"], "zaman": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
        kontrol = validate.kontrol(t, cikti)
        try:
            ornekler = generate.ornekler(t, cikti, uretim)
        except (KeyError, TypeError):
            ornekler = []
            kontrol["genel"].append("birlestirme")
        return ornekler, kontrol, cagrilar
    return [], {"genel": ["ayristirma_ya_da_api"], "varyant": []}, cagrilar


def uret(a):
    dizin = ROOT / "runs" / a.run
    ham = dizin / "raw"
    ts = tohumlar(a.n, a.run, a.seed, a.bolum, a.kume)
    if a.kuru:
        ozet = openrouter.kuru_tahmin(ts, generate.payload, a.model)
        ozet["kume"] = a.kume
        ozet["butce_usd"] = a.butce_usd
        print(json.dumps(ozet, ensure_ascii=False, indent=2))
        return
    ham.mkdir(parents=True, exist_ok=True)
    report.jsonl(dizin / "seeds.jsonl", ts)
    porder = [x.strip() for x in a.provider_order.split(",") if x.strip()] if a.provider_order else None
    chat_fn, key, hata_tur, butce = _saglayici_bagla(a.saglayici, a.butce_usd, porder)
    kabul, ret, cagrilar = [], [], []
    t0 = time.perf_counter()
    with ThreadPoolExecutor(a.workers) as ex:
        isler = {ex.submit(_isle, t, a.model, key, ham, 2, chat_fn, hata_tur): t for t in ts}
        for i, fut in enumerate(as_completed(isler), 1):
            t = isler[fut]
            ornekler, k, c = fut.result()
            cagrilar += c
            _ayir(t, ornekler, k, kabul, ret)
            if i % 10 == 0 or i == len(ts):
                ek = f" · harcanan ${butce.harcanan_usd:.4f}" if butce else ""
                print(f"{i}/{len(ts)} tohum · kabul {len(kabul)} · ret {len(ret)}{ek}", flush=True)
    _yaz(a.run, dizin, ts, kabul, ret, cagrilar, time.perf_counter() - t0)


def _ayir(t, ornekler, k, kabul, ret):
    if not ornekler:
        ret.append({"ornek_id": f"{t['seed_id']}-x", "seed_id": t["seed_id"], "hucre": t["hucre"],
                    "sistem": generate.ogrenci_sistemi(t), "mesajlar": [], "ihlaller": k["genel"]})
    for vi, o in enumerate(ornekler):
        ihlal = k["genel"] + (k["varyant"][vi] if vi < len(k["varyant"]) else [])
        (ret if ihlal else kabul).append(o | ({"ihlaller": ihlal} if ihlal else {}))


def _yaz(run, dizin, ts, kabul, ret, cagrilar, sure):

    # Tohumlar arası tekrar: aynı kullanıcı cümlesi başka bir tohumda zaten kabul edildiyse ret
    tekil = []
    for o in sorted(kabul, key=lambda o: o["ornek_id"]):
        u = validate.katla(o["mesajlar"][0]["content"])
        if any(fuzz.ratio(u, x[1]) >= 93 for x in tekil if x[0] != o["seed_id"]):
            ret.append(o | {"ihlaller": ["tekrar"]})
        else:
            tekil.append((o["seed_id"], u, o))
    kabul = [x[2] for x in tekil]

    report.jsonl(dizin / "accepted.jsonl", kabul)
    report.jsonl(dizin / "rejected.jsonl", ret)
    if cagrilar is not None:
        report.jsonl(dizin / "api_log.jsonl", cagrilar)
    else:
        cagrilar = [json.loads(x) for x in (dizin / "api_log.jsonl").read_text(encoding="utf-8").splitlines()]
    metin = report.rapor(run, ts, kabul, ret, cagrilar, sure)
    (dizin / "report.md").write_text(metin, encoding="utf-8")
    (dizin / "ornekleme.md").write_text(report.ornekleme(kabul, ret), encoding="utf-8")
    print(metin)


def dogrula(a):
    """Kayıtlı ham yanıtları güncel doğrulayıcıyla yeniden değerlendirir (öğretmen çağrısı yok)."""
    dizin = ROOT / "runs" / a.run
    ts = [json.loads(x) for x in (dizin / "seeds.jsonl").read_text(encoding="utf-8").splitlines()]
    kabul, ret = [], []
    for t in ts:
        ornekler, k = [], {"genel": ["ayristirma_ya_da_api"], "varyant": []}
        for yol in sorted((dizin / "raw").glob(f"{t['seed_id']}-*.json"), reverse=True):
            r = json.loads(yol.read_text(encoding="utf-8"))
            try:
                cikti = generate.ayristir(r["content"])
            except (json.JSONDecodeError, TypeError):
                continue
            uretim = {"ogretmen": a.model, "istem_surumu": "?", "dusunme": False, "usage": r["usage"]}
            k = validate.kontrol(t, cikti)
            try:
                ornekler = generate.ornekler(t, cikti, uretim)
            except (KeyError, TypeError):
                k["genel"].append("birlestirme")
            break
        _ayir(t, ornekler, k, kabul, ret)
    _yaz(a.run, dizin, ts, kabul, ret, None, 0)


def yargila(a):
    """accepted.jsonl → judge.jsonl (örnek başına ölçütler + etiket) ve final.jsonl (kullanilamaz/yargisiz hariç)."""
    import collections

    if a.laya and a.saglayici != "evren":
        raise ValueError("--laya yalnız --saglayici evren ile kullanılabilir")

    dizin = ROOT / "runs" / a.run
    kabul = [json.loads(x) for x in (dizin / "accepted.jsonl").read_text(encoding="utf-8").splitlines()]
    gruplar = collections.defaultdict(list)
    for o in kabul:
        gruplar[o["seed_id"]].append(o)
    model = a.model if a.model != "mimo-v2.6-pro" else "deepseek-v4.1-flash"
    if getattr(a, "kuru", False):
        ozet = openrouter.kuru_tahmin(list(gruplar.values()), judge.payload, model)
        ozet["run"] = a.run
        ozet["model"] = model
        ozet["butce_usd"] = a.butce_usd
        print(json.dumps(ozet, ensure_ascii=False, indent=2))
        return

    porder = [x.strip() for x in a.provider_order.split(",") if x.strip()] if a.provider_order else None
    chat_fn, key, hata_tur, butce = _saglayici_bagla(a.saglayici, a.butce_usd, porder)

    def tek(orn):
        denemeler = []
        for _ in range(2):
            try:
                r = chat_fn(judge.payload(orn, model), key)
            except openrouter.ButceAsildi as e:
                return {o["ornek_id"]: {"olcut": None, "etiket": "yargisiz", "gerekce": str(e)} for o in orn}, denemeler
            except hata_tur:
                continue
            kayit = {"usage": r["usage"], "elapsed_s": r["elapsed_s"]}
            if "cost_usd" in r:
                kayit["cost_usd"] = r["cost_usd"]
            denemeler.append(kayit)
            try:
                return judge.etiketler(generate.ayristir(r["content"]), orn), denemeler
            except (json.JSONDecodeError, KeyError, TypeError, AttributeError):
                kayit["ayristirma_hatasi"] = True
                continue
        return {o["ornek_id"]: {"olcut": None, "etiket": "yargisiz", "gerekce": "yargıç hatası"} for o in orn}, denemeler

    def laya(o):
        try:
            return o["ornek_id"], {k: v["noul"] for k, v in karar(judge.laya_govde(o), key)["answers"].items()}
        except (EvrenHata, KeyError):
            return o["ornek_id"], None

    sonuc, kullanim = {}, []
    with ThreadPoolExecutor(a.workers) as ex:
        for i, (et, u_list) in enumerate(ex.map(tek, gruplar.values()), 1):
            sonuc |= et
            kullanim.extend(u_list)
            if i % 25 == 0:
                print(f"yargıç {i}/{len(gruplar)}", flush=True)
    if a.laya:
        with ThreadPoolExecutor(a.workers) as ex:
            for oid, p in ex.map(laya, kabul):
                sonuc[oid]["laya"] = p
    report.jsonl(dizin / "judge_api_log.jsonl", [u for u in kullanim if u])
    report.jsonl(dizin / "judge.jsonl", [{"ornek_id": k, "yargic": model, "istem": judge.ISTEM_SURUMU} | v
                                         for k, v in sorted(sonuc.items())])
    final = [o | {"yargic": sonuc[o["ornek_id"]]} for o in kabul
             if sonuc[o["ornek_id"]]["etiket"] not in ("kullanilamaz", "yargisiz")]
    report.jsonl(dizin / "final.jsonl", final)
    say = collections.Counter(v["etiket"] for v in sonuc.values())
    olcut_hayir = collections.Counter(k for v in sonuc.values() if v["olcut"] for k, b in v["olcut"].items() if not b)
    karar_et = collections.defaultdict(collections.Counter)
    for o in kabul:
        karar_et[o["hucre"]["karar"]][sonuc[o["ornek_id"]]["etiket"]] += 1
    metin = [f"# Yargıç raporu — {a.run} ({model}, {judge.ISTEM_SURUMU})", "",
             f"Kod kurallarını geçen: {len(kabul)} · " + " · ".join(f"{k}: {v}" for k, v in say.most_common()),
             f"Son veri (kullanilamaz hariç): {len(final)}", "", "| Ölçüt | Hayır |", "|---|---|"]
    metin += [f"| {k} | {olcut_hayir[k]} |" for k in judge.OLCUTLER]
    metin += ["", "| Karar | iyi | kusurlu | kullanilamaz |", "|---|---|---|---|"]
    metin += [f"| {k} | {c['iyi']} | {c['kusurlu']} | {c['kullanilamaz']} |" for k, c in karar_et.items()]
    (dizin / "judge_report.md").write_text(NL.join(metin) + NL, encoding="utf-8")
    print(NL.join(metin))


def sadece_tohum(a):
    dizin = ROOT / "runs" / a.run
    dizin.mkdir(parents=True, exist_ok=True)
    report.jsonl(dizin / "seeds.jsonl", tohumlar(a.n, a.run, a.seed, a.bolum, a.kume))
    print(f"{a.n} tohum → {dizin / 'seeds.jsonl'}")


def main():
    p = argparse.ArgumentParser(prog="harness")
    alt = p.add_subparsers(required=True)
    for ad, fn in (("uret", uret), ("tohum", sadece_tohum), ("dogrula", dogrula), ("yargila", yargila)):
        s = alt.add_parser(ad)
        s.add_argument("--run", required=True)
        s.add_argument("--n", type=int, default=40)
        s.add_argument("--seed", type=int, default=0)
        s.add_argument("--model", default="mimo-v2.6-pro")
        s.add_argument("--workers", type=int, default=4)  # EVREN: model başına hesap en fazla 4 eşzamanlı istek
        s.add_argument("--laya", action="store_true")
        s.add_argument("--bolum", default="egitim", choices=["egitim", "degerlendirme"])
        s.add_argument("--kume", default="tam", choices=sorted(KUMELER))
        s.add_argument("--saglayici", default="evren", choices=["evren", "openrouter"])
        s.add_argument("--provider-order", default="", help="OpenRouter sağlayıcı sırası (ör. 'Morph,Particle AI')")
        s.add_argument("--butce-usd", type=float, default=0.75)
        s.add_argument("--kuru", action="store_true", help="API isteği atmadan tohum ve maliyet tahmini göster")
        s.set_defaults(fn=fn)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
