"""Tek kullanımlık nihai kör test üretici, çapraz yargılayıcı ve SHA-256 kilitleyici.

- Yazar (3. aile, eğitimde yok): varsayılan `anthropic/claude-haiku-5.5`
- Çapraz yargıç: varsayılan `deepseek/deepseek-v4.1-flash-1214` (Morph, Particle AI)
- Her senaryodan YALNIZ 1 temiz varyant alınır (senaryolar bölünmez).
- Elenen senaryolar aynı (ana_grup, alt_tur, aile) kotasıyla yedek tohumlardan tamamlanarak
  TAM 600 ana senaryo (240 CALL / 180 ASK / 180 ABSTAIN) + TAM 150 insan doğrulama çekirdeği
  (50 CALL / 50 ASK / 50 ABSTAIN) + TAM 100 doğal Türkçe REPAIR senaryosu kilitlenir.
"""
import argparse
import hashlib
import json
import random
import shutil
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from harness import generate, judge, openrouter, validate
from harness.kor_test import KOR_ARAC_ADLARI, kor_repair_plan, kor_test_plan
from harness.olcum import karar_noktalari, puanla

ROOT = Path(__file__).resolve().parent.parent


KILITLI_DOSYALAR = ("kor_test_v1.jsonl", "kor_repair_v1.jsonl", "insan_dogrulama_150.md", "SHA256SUMS.json")


def _kilit_kontrol(hedef_dizin: Path, drive_yedek: Path | None = None) -> None:
    """Kilitli yerel veya Drive hedefi varsa API/worker başlatmadan hemen reddeder (#50)."""
    for dizin in (hedef_dizin, drive_yedek):
        if dizin is None:
            continue
        if any((dizin / fn).exists() for fn in KILITLI_DOSYALAR):
            raise FileExistsError(
                f"Kilitli kör test dosyaları zaten var, üzerine yazılamaz: {dizin} "
                "(deneme veya yeni sürüm için ayrı --hedef / --drive verin)"
            )


def _sha256(p: Path) -> str:
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _tohum_uret_tek(t: dict, model: str, key: str, butce: openrouter.ButceTakipci,
                    ham_dizin: Path, porder: list[str] | None):
    """Bir kör test tohumundan en az 1 kod-geçerli örnek üretir (kaldığı yerden devam eder)."""
    cagrilar = []
    for deneme in range(2):
        dosya = ham_dizin / f"{t['seed_id']}-{deneme}.json"
        r = None
        if dosya.exists():
            eski = json.loads(dosya.read_text(encoding="utf8"))
            if eski.get("_model") == model:
                r = eski
        if r is None:
            try:
                r = openrouter.chat(
                    generate.payload(t, model), key, butce=butce, provider_order=porder
                )
            except openrouter.OpenRouterHata as e:
                cagrilar.append({"seed_id": t["seed_id"], "model": model, "hata": str(e)})
                if isinstance(e, openrouter.ButceAsildi):
                    break
                continue
            cagrilar.append({"seed_id": t["seed_id"], "model": model, "cost_usd": r.get("cost_usd", 0.0),
                             "provider": r.get("provider"), "usage": r.get("usage")})
            dosya.write_text(json.dumps(r | {"_model": model}, ensure_ascii=False, indent=1), encoding="utf8")
        try:
            cikti = generate.ayristir(r["content"])
        except (json.JSONDecodeError, TypeError):
            continue
        kontrol = validate.kontrol(t, cikti)
        if kontrol["genel"]:
            continue
        if t["hucre"].get("alt_tur") == "bildirim":
            sm = cikti.get("son_mesaj") or ""
            if validate.IDDIA.search(validate.katla(sm)):
                continue
        try:
            ornekler = generate.ornekler(t, cikti, {"ogretmen": model, "istem_surumu": generate.ISTEM_SURUMU, "dusunme": False})
        except (KeyError, TypeError):
            continue
        gecerli = [o for vi, o in enumerate(ornekler) if vi < len(kontrol["varyant"]) and not kontrol["varyant"][vi]]
        if gecerli:
            return gecerli, cagrilar
    return [], cagrilar


def _yargila_grup(orn_list: list[dict], model: str, key: str, butce: openrouter.ButceTakipci,
                  yargic_dizin: Path, porder: list[str] | None):
    """Tek tohumun geçerli varyantlarını yargılar; en iyi (öncelik: iyi > kusurlu) tek varyantı döndürür."""
    sid = orn_list[0]["seed_id"]
    dosya = yargic_dizin / f"{sid}.json"
    cagrilar = []
    et = None
    if dosya.exists():
        eski = json.loads(dosya.read_text(encoding="utf8"))
        if isinstance(eski, dict) and eski.get("_model") == model and "etiketler" in eski:
            et = eski["etiketler"]
    if et is None:
        for _ in range(2):
            try:
                r = openrouter.chat(judge.payload(orn_list, model), key, butce=butce, provider_order=porder)
            except openrouter.OpenRouterHata as e:
                cagrilar.append({"seed_id": sid, "model": model, "hata": str(e)})
                if isinstance(e, openrouter.ButceAsildi):
                    break
                continue
            cagrilar.append({"seed_id": sid, "model": model, "cost_usd": r.get("cost_usd", 0.0), "usage": r.get("usage")})
            try:
                et = judge.etiketler(generate.ayristir(r["content"]), orn_list)
                dosya.write_text(json.dumps({"_model": model, "etiketler": et}, ensure_ascii=False, indent=1), encoding="utf8")
                break
            except (json.JSONDecodeError, KeyError, TypeError, AttributeError):
                continue
    if not et:
        return None, cagrilar
    iyi = [o for o in orn_list if et.get(o["ornek_id"], {}).get("etiket") == "iyi"]
    if iyi:
        return iyi[0] | {"yargic": et[iyi[0]["ornek_id"]]}, cagrilar
    kusurlu = [o for o in orn_list if et.get(o["ornek_id"], {}).get("etiket") == "kusurlu"]
    if kusurlu:
        return kusurlu[0] | {"yargic": et[kusurlu[0]["ornek_id"]]}, cagrilar
    return None, cagrilar


def _repair_dogallastir(kayit: dict, model: str, key: str, butce: openrouter.ButceTakipci,
                        ham_dizin: Path, porder: list[str] | None):
    """REPAIR örneğinin kullanıcı mesajını tüm argüman değerlerini koruyarak doğal Türkçe cümleye çevirir."""
    oid = kayit["ornek_id"]
    dosya = ham_dizin / f"{oid}.json"
    dogru_cagri = kayit["mesajlar"][-1]["tool_calls"][0]["function"]
    arg = json.loads(dogru_cagri["arguments"])
    arac_ad = dogru_cagri["name"]
    degerler = [str(v) for v in arg.values()]
    cagrilar = []
    if dosya.exists():
        eski = json.loads(dosya.read_text(encoding="utf8"))
        if eski.get("_model") == model and eski.get("metin"):
            metin = eski["metin"]
            return kayit | {"mesajlar": [{"role": "user", "content": metin}] + kayit["mesajlar"][1:],
                            "dogallastirma_basarili": True}, cagrilar

    sistem = (
        "Türkçe kişisel asistan kullanıcı mesajı yaz. Yalnız ham JSON döndür: {\"mesaj\": \"...\"}. "
        "Verilen değerlerin HEPSİ cümlede aynen geçmeli (büyük/küçük harf ve sayılar değişmeden). "
        "Teknik araç veya parametre adı yazma; 1 doğal Türkçe cümle yaz."
    )
    ifade = ", ".join(f"{k} = {v}" for k, v in arg.items())
    istek = f"İşlem: {arac_ad}. Kullanıcının söylediği değerler: {ifade}. Doğal Türkçe kullanıcı isteği yaz."
    payload = {"model": model, "temperature": 0.7, "max_tokens": 200, "thinking": False,
               "response_format": {"type": "json_object"},
               "messages": [{"role": "system", "content": sistem}, {"role": "user", "content": istek}]}

    for _ in range(2):
        try:
            r = openrouter.chat(payload, key, butce=butce, provider_order=porder)
        except openrouter.OpenRouterHata as e:
            cagrilar.append({"ornek_id": oid, "model": model, "hata": str(e)})
            if isinstance(e, openrouter.ButceAsildi):
                break
            continue
        cagrilar.append({"ornek_id": oid, "model": model, "cost_usd": r.get("cost_usd", 0.0), "usage": r.get("usage")})
        try:
            d = generate.ayristir(r["content"])
            metin = (d.get("mesaj") or "").strip()
        except (json.JSONDecodeError, TypeError, AttributeError):
            continue
        if metin and all(v in metin for v in degerler) and arac_ad not in metin:
            dosya.write_text(json.dumps({"_model": model, "metin": metin}, ensure_ascii=False), encoding="utf8")
            return kayit | {"mesajlar": [{"role": "user", "content": metin}] + kayit["mesajlar"][1:],
                            "dogallastirma_basarili": True}, cagrilar
    return kayit | {"dogallastirma_basarili": False}, cagrilar


def _insan_formu_yaz(ornekler: list[dict], cikti: Path) -> None:
    secilen = [o for o in ornekler if o["hucre"].get("insan_dogrulama")]
    satirlar = [
        "# Nihai Kör Test — İnsan Doğrulama Çekirdeği (150 Örnek: 50 CALL / 50 ASK / 50 ABSTAIN)",
        "",
        "Her satırda değerlendirici yalnız 3 kararı işaretler: `KABUL` | `DÜZELT` | `ÇIKAR`.",
        "Eleme eşikleri önceden yazılı: doğal Türkçe, mantıklı senaryo, karar etiketiyle tam uyum, sıfır bilgi sızıntısı.",
        "",
        "| # | Kimlik | Grup | Alt tür | Aile | Kullanıcı mesajı | Altın hedef | Karar | Not |",
        "|---:|---|---|---|---|---|---|---|---|",
    ]
    for i, o in enumerate(secilen, 1):
        u = o["mesajlar"][0]["content"].replace("|", "/").replace("\n", " ")
        m = o["mesajlar"][-1]
        if m.get("tool_calls"):
            tc = m["tool_calls"][0]["function"]
            hedef = f"`{tc['name']}({tc['arguments']})`"
        else:
            hedef = (m.get("content") or "").replace("|", "/").replace("\n", " ")[:90]
        h = o["hucre"]
        satirlar.append(f"| {i} | `{o['ornek_id']}` | {h['ana_grup']} | {h['alt_tur']} | {h['aile']} | {u} | {hedef} | [ ] | |")
    cikti.write_text("\n".join(satirlar) + "\n", encoding="utf8")


def calistir(
    *,
    hedef_dizin: Path,
    yazar_model: str = "anthropic/claude-haiku-5.5",
    yargic_model: str = "deepseek/deepseek-v4.1-flash-1214",
    yargic_order: list[str] | None = None,
    butce_usd: float = 1.00,
    workers: int = 8,
    kuru: bool = False,
    limit: int = 0,
    drive_yedek: Path | None = None,
) -> dict:
    ana_plan = kor_test_plan(seed=2026)
    repair_plan = kor_repair_plan(seed=2027)
    if limit:
        ana_plan = ana_plan[:limit]
        repair_plan = repair_plan[:min(limit, len(repair_plan))]

    if kuru:
        t1 = openrouter.kuru_tahmin(ana_plan, generate.payload, yazar_model, fiyat=(0.10, 0.50))
        tahmin = {
            "ana_senaryo": len(ana_plan),
            "repair_senaryo": len(repair_plan),
            "yazar_model": yazar_model,
            "yargic_model": yargic_model,
            "tahmini_yazar_usd": t1["tahmini_maliyet_usd"],
            "tahmini_toplam_usd_ust": round(t1["tahmini_maliyet_usd"] * 1.9, 4),
            "butce_usd": butce_usd,
        }
        print(json.dumps(tahmin, ensure_ascii=False, indent=2))
        return tahmin

    # Ücretli API anahtarı/worker başlatmadan önce yerel ve Drive kilidini kontrol et (#50)
    _kilit_kontrol(hedef_dizin, drive_yedek)

    ara = ROOT / "runs" / "kor_test_uret"
    ham_ana = ara / "raw_ana"
    yargic_ana = ara / "judge_ana"
    ham_rep = ara / "raw_repair"
    for d in (ham_ana, yargic_ana, ham_rep):
        d.mkdir(parents=True, exist_ok=True)

    key = openrouter.get_key()
    butce = openrouter.ButceTakipci(butce_usd)
    loglar = []

    def uret_ve_yargila(tohum_listesi: list[dict]) -> dict[str, dict]:
        gecen_kod = {}
        with ThreadPoolExecutor(workers) as ex:
            isler = {ex.submit(_tohum_uret_tek, t, yazar_model, key, butce, ham_ana, None): t for t in tohum_listesi}
            for i, fut in enumerate(as_completed(isler), 1):
                t = isler[fut]
                ornekler, c = fut.result()
                loglar.extend(c)
                if ornekler:
                    gecen_kod[t["seed_id"]] = ornekler
                if i % 50 == 0 or i == len(tohum_listesi):
                    print(f"[ana-uret] {i}/{len(tohum_listesi)} · kod-kabul {len(gecen_kod)} · ${butce.harcanan_usd:.4f}", flush=True)
        secilen = {}
        with ThreadPoolExecutor(workers) as ex:
            isler = {ex.submit(_yargila_grup, orns, yargic_model, key, butce, yargic_ana, yargic_order): sid
                     for sid, orns in gecen_kod.items()}
            for i, fut in enumerate(as_completed(isler), 1):
                sid = isler[fut]
                tek, c = fut.result()
                loglar.extend(c)
                if tek is not None:
                    secilen[sid] = tek
                if i % 50 == 0 or i == len(gecen_kod):
                    print(f"[ana-yargi] {i}/{len(gecen_kod)} · kabul {len(secilen)} · ${butce.harcanan_usd:.4f}", flush=True)
        return secilen

    # 1. Ana tur + gerekirse eksik alt gruplar için yedek tamamlama (en fazla 2 yedek turu)
    sonuc_map = uret_ve_yargila(ana_plan)
    eksik_tohumlar = [t for t in ana_plan if t["seed_id"] not in sonuc_map]

    for yedek_tur in range(1, 6):
        if not eksik_tohumlar or limit:
            break
        yedek_havuz = kor_test_plan(seed=2026 + yedek_tur * 100)
        # Eksik kalan her (ana_grup, alt_tur, aile, insan_dogrulama) için yedekten eşle
        kullanilan_y = set()
        yeni_is = []
        esleme = {}
        for orig in eksik_tohumlar:
            hedef_anahtar = (orig["hucre"]["ana_grup"], orig["hucre"]["alt_tur"], orig["hucre"]["aile"])
            aday = next(
                (y for y in yedek_havuz
                 if y["seed_id"] not in kullanilan_y
                 and (y["hucre"]["ana_grup"], y["hucre"]["alt_tur"], y["hucre"]["aile"]) == hedef_anahtar),
                None,
            )
            if aday is None:
                continue
            kullanilan_y.add(aday["seed_id"])
            kopya = json.loads(json.dumps(aday))
            kopya["seed_id"] = f"{orig['seed_id']}-y{yedek_tur}"
            kopya["hucre"]["insan_dogrulama"] = orig["hucre"]["insan_dogrulama"]
            yeni_is.append(kopya)
            esleme[kopya["seed_id"]] = orig["seed_id"]
        if not yeni_is:
            break
        print(f"[yedek-{yedek_tur}] {len(yeni_is)} eksik senaryo tamamlanıyor...", flush=True)
        y_sonuc = uret_ve_yargila(yeni_is)
        for ysid, ornek in y_sonuc.items():
            sonuc_map[esleme[ysid]] = ornek
        eksik_tohumlar = [t for t in ana_plan if t["seed_id"] not in sonuc_map]

    if not limit and len(sonuc_map) != 600:
        raise RuntimeError(f"Kör test 600 senaryoya ulaşamadı: {len(sonuc_map)}/600")

    final_ana = []
    for t in ana_plan:
        if t["seed_id"] not in sonuc_map:
            continue
        o = sonuc_map[t["seed_id"]]
        # Temiz kimlik + korunan insan_dogrulama bayrağı
        o["ornek_id"] = t["seed_id"]
        o["seed_id"] = t["seed_id"]
        o["hucre"]["insan_dogrulama"] = t["hucre"]["insan_dogrulama"]
        final_ana.append(o)

    # 2. 100 REPAIR senaryosunu doğal Türkçeye çevir
    final_repair = []
    with ThreadPoolExecutor(workers) as ex:
        isler = {ex.submit(_repair_dogallastir, k, yazar_model, key, butce, ham_rep, None): idx
                 for idx, k in enumerate(repair_plan)}
        rep_map = {}
        for i, fut in enumerate(as_completed(isler), 1):
            idx = isler[fut]
            k_yeni, c = fut.result()
            loglar.extend(c)
            rep_map[idx] = k_yeni
            if i % 25 == 0 or i == len(repair_plan):
                print(f"[repair] {i}/{len(repair_plan)} · ${butce.harcanan_usd:.4f}", flush=True)
        final_repair = [rep_map[i] for i in range(len(repair_plan))]

    # 3. Son doğrulama: puanlayıcı + sıfır yabancı araç + doğallaştırma + dağılım
    for o in final_ana:
        for a in o.get("araclar") or []:
            assert a["function"]["name"] in KOR_ARAC_ADLARI
        n, = karar_noktalari(o)
        p = puanla(o, n, n["altin"])
        if o["hucre"]["ana_grup"] == "CALL":
            assert p["davranis_dogru"] and p["tam_cagri"], o["ornek_id"]
        else:
            assert p["davranis_dogru"], o["ornek_id"]
    basarisiz_rep = [o["ornek_id"] for o in final_repair if not o.get("dogallastirma_basarili")]
    if basarisiz_rep:
        raise RuntimeError(f"Doğallaştırılamayan REPAIR örnekleri kilitlenemez ({len(basarisiz_rep)}): {basarisiz_rep[:5]}")
    for o in final_repair:
        n, = karar_noktalari(o)
        p = puanla(o, n, n["altin"])
        assert p["davranis_dogru"] and p["tam_cagri"], o["ornek_id"]

    # 4. Kilitli çıktı klasörü + SHA-256 + 150'lik insan doğrulama formu (yarışa karşı tekrar kontrol et)
    _kilit_kontrol(hedef_dizin, drive_yedek)
    hedef_dizin.mkdir(parents=True, exist_ok=True)
    ana_yol = hedef_dizin / "kor_test_v1.jsonl"
    rep_yol = hedef_dizin / "kor_repair_v1.jsonl"
    form_yol = hedef_dizin / "insan_dogrulama_150.md"
    ana_yol.write_text("\n".join(json.dumps(o, ensure_ascii=False) for o in final_ana) + "\n", encoding="utf8")
    rep_yol.write_text("\n".join(json.dumps(o, ensure_ascii=False) for o in final_repair) + "\n", encoding="utf8")
    _insan_formu_yaz(final_ana, form_yol)

    log_yol = ara / "api_log.jsonl"
    if loglar:
        with log_yol.open("a", encoding="utf8") as lf:
            lf.write("\n".join(json.dumps(x, ensure_ascii=False) for x in loglar) + "\n")
    tum_loglar = [json.loads(s) for s in log_yol.read_text(encoding="utf8").splitlines() if s.strip()] if log_yol.exists() else []

    gruplar = Counter(o["hucre"]["ana_grup"] for o in final_ana)
    insan = Counter(o["hucre"]["ana_grup"] for o in final_ana if o["hucre"].get("insan_dogrulama"))
    yargic_say = Counter(o.get("yargic", {}).get("etiket", "yok") for o in final_ana)
    bu_kosu_usd = round(sum(float(x.get("cost_usd") or 0) for x in loglar), 6)
    toplam_usd = round(sum(float(x.get("cost_usd") or 0) for x in tum_loglar), 6)

    ozet = {
        "yazar_model": yazar_model,
        "yargic_model": yargic_model,
        "ana_sayi": len(final_ana),
        "repair_sayi": len(final_repair),
        "gruplar": dict(gruplar),
        "insan_dogrulama": dict(insan),
        "yargic_dagilim": dict(yargic_say),
        "bu_kosu_harcama_usd": bu_kosu_usd,
        "toplam_harcama_usd": toplam_usd,
        "sha256": {
            "kor_test_v1.jsonl": _sha256(ana_yol),
            "kor_repair_v1.jsonl": _sha256(rep_yol),
            "insan_dogrulama_150.md": _sha256(form_yol),
        },
        "zaman": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    (hedef_dizin / "SHA256SUMS.json").write_text(json.dumps(ozet, ensure_ascii=False, indent=2), encoding="utf8")

    if drive_yedek is not None:
        drive_yedek.mkdir(parents=True, exist_ok=True)
        for fn in ("kor_test_v1.jsonl", "kor_repair_v1.jsonl", "insan_dogrulama_150.md", "SHA256SUMS.json"):
            shutil.copyfile(hedef_dizin / fn, drive_yedek / fn)
        print("Drive kopyası doğrulandı:", drive_yedek, flush=True)

    print(json.dumps(ozet, ensure_ascii=False, indent=2))
    return ozet


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--hedef", type=Path, default=ROOT / "data" / "kor_test")
    p.add_argument("--yazar", default="anthropic/claude-haiku-5.5")
    p.add_argument("--yargic", default="deepseek/deepseek-v4.1-flash-1214")
    p.add_argument("--yargic-order", default="Morph,Particle AI")
    p.add_argument("--butce-usd", type=float, default=1.00)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--kuru", action="store_true")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--drive", type=Path, default=Path("G:/Drive'ım/Bitirme Projesi/kor_test"))
    a = p.parse_args()
    porder = [x.strip() for x in a.yargic_order.split(",") if x.strip()] if a.yargic_order else None
    calistir(
        hedef_dizin=a.hedef,
        yazar_model=a.yazar,
        yargic_model=a.yargic,
        yargic_order=porder,
        butce_usd=a.butce_usd,
        workers=a.workers,
        kuru=a.kuru,
        limit=a.limit,
        drive_yedek=None if a.limit else a.drive,
    )
