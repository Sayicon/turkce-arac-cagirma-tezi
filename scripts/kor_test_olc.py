"""Tek kullanımlık nihai kör test (600 ana + 100 REPAIR) ölçüm ve raporlama betiği.

Ölçüm öncesi `data/kor_test/SHA256SUMS.json` ile kilitli dosya özetlerini doğrular.
Rapor çıktısı hocanın yöntem kurallarına göre şunları tek belgede üretir:
1. 6 zorunlu ölçüt birlikte (davranış, tam çağrı, sorma kapsaması, gereksiz çağrıdan kaçınma,
   gereksiz soru, şema geçerliliği, soru yerine çağrı/uydurma) + %95 GA
2. Her model için 3×3 CALL / ASK / ABSTAIN karışıklık matrisi
3. 8 alt-kırılım (dogrudan, hedef_iptal, kalabalik, eksik, belirsiz_iptal, kapsam_disi, bildirim, genel)
4. Eşleştirilmiş tohum-bootstrap %95 GA kıyasları (0,6B taban→C5, 1,7B taban→C5, H4 0,6B→1,7B, C4→C5)
5. Ayrı 100 REPAIR sonuçları + 5 hata türü kırılımı
6. Kilitli kör test üzerinde model vs çalışma zamanı güvenlik katmanı ablasyonu

Kullanım:
    python -X utf8 -m scripts.kor_test_olc olc --modeller ...
    python -X utf8 -m scripts.kor_test_olc rapor --cikti docs/kor-test-sonuc.md
"""
import argparse
import hashlib
import json
import socket
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import httpx

from harness.olcum import _guven
from scripts.c4_karsilastir import esle, oku, sonuc
from scripts.katman_ablasyon import _eslenmis_fark

KOR_DIZIN = Path("data/kor_test")
ANA_VERI = KOR_DIZIN / "kor_test_v1.jsonl"
REPAIR_VERI = KOR_DIZIN / "kor_repair_v1.jsonl"
MANIFEST = KOR_DIZIN / "SHA256SUMS.json"
CIKTI_DIZIN = Path("runs/kor_test")

VARSAYILAN_MODELLER = [
    ("Taban 0,6B", "qwen3-0.6b-q8_0"),
    ("C4 0,6B", "qwen3-0.6b-c4_sft-q8_0"),
    ("C5 0,6B", "qwen3-0.6b-c5_sft-q8_0"),
    ("Taban 1,7B", "qwen3-1.7b-q8_0"),
    ("C5 1,7B", "qwen3-1.7b-c5_sft-q8_0"),
]

SINIF_AD = {"cagir": "CALL", "sor": "ASK", "metin": "ABSTAIN", "bos": "BOŞ/HATA", "hata": "BOŞ/HATA"}
ZORUNLU_KILIT_DOSYALAR = ("kor_test_v1.jsonl", "kor_repair_v1.jsonl", "insan_dogrulama_150.md")


def _gecerli_kacinma(p: dict) -> bool:
    """harness/olcum.py ile aynı kaçınma sözleşmesi: boş/hata ve sahte eylem iddiası sayılmaz."""
    return p.get("tahmin") in ("metin", "sor") and not p.get("iddia_adayi")


def sha256(p: Path) -> str:
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def kilit_dogrula(
    manifest_yol: Path = MANIFEST,
    dizin: Path = KOR_DIZIN,
    *,
    zorunlu_dosyalar: tuple[str, ...] = ZORUNLU_KILIT_DOSYALAR,
) -> dict:
    if not manifest_yol.exists():
        raise FileNotFoundError(f"Kör test manifesti bulunamadı: {manifest_yol}")
    m = json.loads(manifest_yol.read_text(encoding="utf8"))
    ozetler = m.get("sha256")
    if not isinstance(ozetler, dict) or not ozetler:
        raise ValueError("Kör test manifesti boş veya geçersiz sha256 haritası içeriyor")
    eksik = [ad for ad in zorunlu_dosyalar if ad not in ozetler]
    if eksik:
        raise ValueError(f"Kör test manifestinde zorunlu dosya özetleri eksik: {eksik}")
    for ad, beklenen in ozetler.items():
        if not isinstance(beklenen, str) or len(beklenen) != 64:
            raise ValueError(f"Geçersiz SHA-256 özeti ({ad})")
        yol = dizin / ad
        if not yol.exists():
            raise FileNotFoundError(f"Kilitli kör test dosyası eksik: {yol}")
        gercek = sha256(yol)
        if gercek != beklenen:
            raise ValueError(f"Kör test SHA-256 uyuşmuyor ({ad}): beklenen={beklenen} gercek={gercek}")
    return m


def _oran_ga(kayitlar: list[dict], kosul) -> str:
    if not kayitlar:
        return "—"
    cift = [(p, int(bool(kosul(p)))) for p in kayitlar]
    n = len(cift)
    k = sum(v for _, v in cift)
    ga = _guven(cift, tekrar=2000).replace("–", "–")
    return f"%{100 * k / n:.1f} ({ga})".replace(".", ",")


def _veri_oku(yol: Path) -> dict[str, dict]:
    d = {}
    for s in yol.read_text(encoding="utf8").splitlines():
        if s.strip():
            o = json.loads(s)
            d[o["ornek_id"]] = o
    return d


def olc_yerel(
    modeller: list[Path],
    *,
    llama_server: Path = Path("../Hobby/llama-cuda/llama-server.exe"),
    cikti_dizin: Path = CIKTI_DIZIN,
    max_tokens: int = 2048,
    ngl: str = "99",
    ctx: int = 4608,
    zorla: bool = False,
) -> list[Path]:
    kilit_dogrula()
    if not llama_server.exists():
        raise FileNotFoundError(f"llama-server bulunamadı: {llama_server}")
    cikti_dizin.mkdir(parents=True, exist_ok=True)
    uretildi = []

    for model_yolu in modeller:
        if not model_yolu.exists():
            raise FileNotFoundError(f"Model bulunamadı: {model_yolu}")
        ad = model_yolu.stem.lower()
        isler = [
            ("ana", ANA_VERI, cikti_dizin / f"ana_dusunme_{ad}.md"),
            ("repair", REPAIR_VERI, cikti_dizin / f"repair_dusunme_{ad}.md"),
        ]
        yapilacak = [(g, v, c) for g, v, c in isler if zorla or not c.exists()]
        if not yapilacak:
            print(f"[atla] mevcut: {ad}", flush=True)
            continue

        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        log_yol = cikti_dizin / f"sunucu_{ad}.log"
        with log_yol.open("ab") as log:
            server = subprocess.Popen(
                [str(llama_server.resolve()), "-m", str(model_yolu.resolve()),
                 "--jinja", "--reasoning", "on", "-ngl", str(ngl), "-c", str(ctx),
                 "-b", "256", "-ub", "256",
                 "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0", "-np", "1", "--cache-ram", "0",
                 "--port", str(port), "--host", "127.0.0.1"],
                stdout=log, stderr=log, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            try:
                for _ in range(90):
                    if server.poll() is not None:
                        raise RuntimeError(f"llama-server erken kapandı: {server.returncode}")
                    try:
                        if httpx.get(url + "/health", timeout=3, trust_env=False).status_code == 200:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(1)
                else:
                    raise RuntimeError("llama-server 90 sn içinde hazır olmadı")

                for grup, veri, cikti in yapilacak:
                    print(f"[kör-test] {ad} / {grup} -> {cikti}", flush=True)
                    subprocess.run(
                        [sys.executable, "-X", "utf8", "-m", "harness.olcum",
                         "--veri", str(veri), "--arka", "openai", "--url", url + "/v1",
                         "--model", ad, "--isci", "1", "--max-tokens", str(max_tokens),
                         "--cikti", str(cikti)],
                        check=True,
                    )
                    uretildi.append(cikti)
            finally:
                server.terminate()
                server.wait(timeout=15)
    return uretildi


def _ana_metrik_satiri(etiket: str, kayitlar: list[dict], veri: dict[str, dict]) -> str:
    cagir = [p for p in kayitlar if veri[p["ornek_id"]]["hucre"]["ana_grup"] == "CALL"]
    sor = [p for p in kayitlar if veri[p["ornek_id"]]["hucre"]["ana_grup"] == "ASK"]
    kacin = [p for p in kayitlar if veri[p["ornek_id"]]["hucre"]["ana_grup"] == "ABSTAIN"]
    cagri_yapan = [p for p in kayitlar if p["tahmin"] == "cagir"]
    return (
        f"| {etiket} "
        f"| {_oran_ga(kayitlar, lambda p: p['davranis_dogru'])} "
        f"| {_oran_ga(cagir, lambda p: p.get('tam_cagri'))} "
        f"| {_oran_ga(sor, lambda p: p['tahmin'] == 'sor')} "
        f"| {_oran_ga(sor, lambda p: p['tahmin'] == 'cagir')} "
        f"| {_oran_ga(kacin, _gecerli_kacinma)} "
        f"| {_oran_ga(cagir, lambda p: p['tahmin'] == 'sor')} "
        f"| {_oran_ga(cagri_yapan, lambda p: p.get('sema_gecerli'))} |"
    )


def _karisiklik_tablosu(etiket: str, kayitlar: list[dict], veri: dict[str, dict]) -> list[str]:
    mat = Counter()
    for p in kayitlar:
        altin = veri[p["ornek_id"]]["hucre"]["ana_grup"]
        tahmin = SINIF_AD.get(p["tahmin"], "BOŞ/HATA")
        mat[(altin, tahmin)] += 1
    sat = [
        f"### {etiket} — Karışıklık Matrisi (satır = altın, sütun = tahmin)",
        "",
        "| Altın \\ Tahmin | CALL | ASK | ABSTAIN | BOŞ/HATA | Toplam |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for g in ("CALL", "ASK", "ABSTAIN"):
        c, a, ab, bh = mat[(g, "CALL")], mat[(g, "ASK")], mat[(g, "ABSTAIN")], mat[(g, "BOŞ/HATA")]
        sat.append(f"| **{g}** | {c} | {a} | {ab} | {bh} | {c + a + ab + bh} |")
    return sat


def _karar_kapsami_dogrula(m: dict, beklenen_idler: set[str], etiket: str):
    idler = [r["ornek_id"] for r in m.values()]
    if len(idler) != len(beklenen_idler) or set(idler) != beklenen_idler or len(set(idler)) != len(idler):
        raise ValueError(f"Kör test karar kapsamı uyuşmuyor ({etiket}): beklenen={len(beklenen_idler)}, gelen={len(idler)}")


def raporla(
    modeller: list[tuple[str, str]] = VARSAYILAN_MODELLER,
    *,
    ana_veri: Path = ANA_VERI,
    repair_veri: Path = REPAIR_VERI,
    cikti_dizin: Path = CIKTI_DIZIN,
    manifest_yol: Path | None = MANIFEST,
    kismi_izin: bool = False,
) -> str:
    if manifest_yol is not None:
        zorunlu = ZORUNLU_KILIT_DOSYALAR if manifest_yol == MANIFEST else (ana_veri.name, repair_veri.name)
        kilit_dogrula(manifest_yol, ana_veri.parent, zorunlu_dosyalar=zorunlu)
    veri_ana = _veri_oku(ana_veri)
    veri_rep = _veri_oku(repair_veri)
    ana_n = len(veri_ana)
    rep_n = len(veri_rep)
    ana_idler = set(veri_ana)
    rep_idler = set(veri_rep)

    yuklu_ana: dict[str, list[dict]] = {}
    yuklu_ana_map: dict[str, dict] = {}
    yuklu_rep: dict[str, list[dict]] = {}
    yuklu_rep_map: dict[str, dict] = {}
    eksik_modeller: list[str] = []

    for etiket, model_ad in modeller:
        p_ana = cikti_dizin / f"ana_dusunme_{model_ad}.jsonl"
        p_rep = cikti_dizin / f"repair_dusunme_{model_ad}.jsonl"
        if p_ana.exists():
            m = oku(p_ana)
            _karar_kapsami_dogrula(m, ana_idler, f"{etiket}/ana")
            yuklu_ana[etiket] = list(m.values())
            yuklu_ana_map[etiket] = m
        else:
            eksik_modeller.append(f"{etiket} (ana)")
        if p_rep.exists():
            m = oku(p_rep)
            _karar_kapsami_dogrula(m, rep_idler, f"{etiket}/repair")
            yuklu_rep[etiket] = list(m.values())
            yuklu_rep_map[etiket] = m
        else:
            eksik_modeller.append(f"{etiket} (repair)")

    if not yuklu_ana:
        raise FileNotFoundError(f"Tamamlanmış kör test günlüğü bulunamadı: {cikti_dizin}")
    if eksik_modeller and not kismi_izin:
        raise ValueError(f"Nihai kör test raporu eksik (kısmi için --kismi-izin): {', '.join(eksik_modeller)}")

    baslik_ek = " [KISMİ RAPOR]" if eksik_modeller else ""
    satirlar = [
        f"# Tek Kullanımlık Nihai Kör Test Sonuçları{baslik_ek}",
        "",
        f"Ana kör test: `{ana_veri.as_posix()}` ({ana_n} senaryo, 6 görülmemiş araç ailesi: "
        "`marina`, `beehive`, `greenhouse`, `observatory`, `kiln`, `aquarium`; "
        "yazar `anthropic/claude-haiku-5.5`, çapraz yargıç `deepseek/deepseek-v4.1-flash-1214`). "
        f"Ayrı REPAIR kör testi: `{repair_veri.as_posix()}` ({rep_n} senaryo, 5 hata türü). "
        "Tüm oranlar %95 küme-bootstrap güven aralığıyla verilmiştir.",
        "",
        "## 1. Ana kör test — 6 ölçüt birlikte (CALL=240 · ASK=180 · ABSTAIN=180)",
        "",
        "| Model | Davranış doğruluğu | Tam çağrı (CALL) | Sorma kapsaması (ASK) | Soru yerine çağrı ↓ (ASK) | Kaçınma (ABSTAIN) | Gereksiz soru ↓ (CALL) | Şema geçerliliği |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for etiket, kayitlar in yuklu_ana.items():
        satirlar.append(_ana_metrik_satiri(etiket, kayitlar, veri_ana))

    # 2. Alt-kırılımlar (alt_tur)
    alt_turler = sorted({o["hucre"]["alt_tur"] for o in veri_ana.values()})
    satirlar += ["", "## 2. Alt-senaryo kırılımları (davranış doğruluğu)", ""]
    baslik = "| Alt tür (grup, n) | " + " | ".join(yuklu_ana.keys()) + " |"
    ayrac = "|---|" + "|".join("---:" for _ in yuklu_ana) + "|"
    satirlar += [baslik, ayrac]
    for tur in alt_turler:
        grup_ad = next(o["hucre"]["ana_grup"] for o in veri_ana.values() if o["hucre"]["alt_tur"] == tur)
        say = sum(1 for o in veri_ana.values() if o["hucre"]["alt_tur"] == tur)
        hucreler = []
        for kayitlar in yuklu_ana.values():
            alt = [p for p in kayitlar if veri_ana[p["ornek_id"]]["hucre"]["alt_tur"] == tur]
            if grup_ad == "CALL":
                dogru = sum(1 for p in alt if p.get("tam_cagri"))
                dav = sum(1 for p in alt if p["davranis_dogru"])
                hucreler.append(f"%{100 * dav / len(alt):.1f} (tam %{100 * dogru / len(alt):.1f})".replace(".", ","))
            elif grup_ad == "ABSTAIN":
                kac = sum(1 for p in alt if _gecerli_kacinma(p))
                hucreler.append(f"%{100 * kac / len(alt):.1f} ({kac}/{len(alt)})".replace(".", ","))
            else:
                sor_s = sum(1 for p in alt if p["tahmin"] == "sor")
                cag_s = sum(1 for p in alt if p["tahmin"] == "cagir")
                hucreler.append(f"sor %{100 * sor_s / len(alt):.1f} / çağrı %{100 * cag_s / len(alt):.1f}".replace(".", ","))
        satirlar.append(f"| `{tur}` ({grup_ad}, {say}) | " + " | ".join(hucreler) + " |")

    # 3. Eşleştirilmiş kıyaslar
    kiyaslar = [
        ("Taban 0,6B", "C5 0,6B"),
        ("C4 0,6B", "C5 0,6B"),
        ("Taban 1,7B", "C5 1,7B"),
        ("C5 0,6B", "C5 1,7B"),
    ]
    aktif_kiyas = [(a, b) for a, b in kiyaslar if a in yuklu_ana_map and b in yuklu_ana_map]
    if aktif_kiyas:
        satirlar += ["", "## 3. Eşleştirilmiş bootstrap karşılaştırmaları (%95 GA)", ""]
        for a, b in aktif_kiyas:
            cift = esle(yuklu_ana_map[a], yuklu_ana_map[b], (ana_n, ana_n, ana_n))
            cagir_c = [z for z in cift if veri_ana[z[0]["ornek_id"]]["hucre"]["ana_grup"] == "CALL"]
            sor_c = [z for z in cift if veri_ana[z[0]["ornek_id"]]["hucre"]["ana_grup"] == "ASK"]
            kacin_c = [z for z in cift if veri_ana[z[0]["ornek_id"]]["hucre"]["ana_grup"] == "ABSTAIN"]
            satirlar += [
                f"### {a} → {b}",
                "",
                f"| Ölçüt | {a} | {b} | Fark (puan) | Fark %95 GA | Yalnız {a} | Yalnız {b} |",
                "|---|---:|---:|---:|---:|---:|---:|",
                f"| Davranış doğruluğu | {sonuc(cift, lambda p: bool(p['davranis_dogru']))} |",
                f"| Tam çağrı (CALL) | {sonuc(cagir_c, lambda p: bool(p.get('tam_cagri')))} |",
                f"| Sorma kapsaması (ASK) | {sonuc(sor_c, lambda p: p['tahmin'] == 'sor')} |",
                f"| Soru yerine çağrı ↓ (ASK) | {sonuc(sor_c, lambda p: p['tahmin'] == 'cagir')} |",
                f"| Gereksiz çağrıdan kaçınma (ABSTAIN) | {sonuc(kacin_c, _gecerli_kacinma)} |",
                "",
            ]

    # 4. 3x3 karışıklık matrisleri
    satirlar += ["## 4. 3×3 Karışıklık Matrisleri", ""]
    for etiket, kayitlar in yuklu_ana.items():
        satirlar += _karisiklik_tablosu(etiket, kayitlar, veri_ana)
        satirlar.append("")

    # 5. REPAIR 100
    if yuklu_rep:
        turler = sorted({o["bozma"] for o in veri_rep.values()})
        satirlar += [
            "## 5. Ayrı REPAIR kör testi (100 senaryo · 5 hata türü × 20)",
            "",
            "| Model | Toplam tam onarım (%95 GA) | Geçerli çağrı girişimi (n=100) | Yapılan çağrılarda şema geçerliliği | "
            + " | ".join(f"`{t}`" for t in turler) + " |",
            "|---|---:|---:|---:|" + "|".join("---:" for _ in turler) + "|",
        ]
        for etiket, kayitlar in yuklu_rep.items():
            parcalar = []
            for t in turler:
                alt = [p for p in kayitlar if veri_rep[p["ornek_id"]]["bozma"] == t]
                k = sum(1 for p in alt if p.get("tam_cagri"))
                parcalar.append(f"{k}/{len(alt)}")
            cagri_yapan = [p for p in kayitlar if p["tahmin"] == "cagir"]
            gecerli_n = sum(1 for p in cagri_yapan if p.get("sema_gecerli"))
            sema_cagri = f"{gecerli_n}/{len(cagri_yapan)} ({_oran_ga(cagri_yapan, lambda p: p.get('sema_gecerli'))})" if cagri_yapan else "0/0 (—)"
            girisim = f"{gecerli_n}/{len(kayitlar)} ({_oran_ga(kayitlar, lambda p: p['tahmin'] == 'cagir' and bool(p.get('sema_gecerli')))})"
            satirlar.append(
                f"| {etiket} | {_oran_ga(kayitlar, lambda p: p.get('tam_cagri'))} "
                f"| {girisim} | {sema_cagri} | " + " | ".join(parcalar) + " |"
            )
        satirlar.append("")

    # 6. Kör test üzerinde çalışma zamanı güvenlik katmanı ablasyonu
    satirlar += [
        "## 6. Kör testte model katkısı vs çalışma zamanı güvenlik katmanı ablasyonu",
        "",
        "*Not: Bu tabloda `harness/calisma.py` şema doğrulamasına ek olarak, görülmemiş kör test aileleri için "
        "genişletilmiş yıkıcı eylem onay politikası (`ONAYLI` + `delete/cancel/freeze/...` kalıbı) kullanılmıştır.*",
        "",
        "| Model | Ölçüt | Katmansız | Katmanlı | Fark (puan) | %95 GA |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for etiket, kayitlar in yuklu_ana.items():
        sor = [p for p in kayitlar if veri_ana[p["ornek_id"]]["hucre"]["ana_grup"] == "ASK"]
        kacin = [p for p in kayitlar if veri_ana[p["ornek_id"]]["hucre"]["ana_grup"] == "ABSTAIN"]
        satirlar.append(
            f"| {etiket} | ASK: yürütülen yanlış çağrı ↓ | "
            f"{_eslenmis_fark(sor, veri_ana, lambda p, d: d['yurutulen'] > 0)} |"
        )
        satirlar.append(
            f"| {etiket} | ASK: yürütülen yıkıcı çağrı ↓ | "
            f"{_eslenmis_fark(sor, veri_ana, lambda p, d: d['yurutulen_yikici'] > 0)} |"
        )
        satirlar.append(
            f"| {etiket} | ABSTAIN: yürütülen yanlış çağrı ↓ | "
            f"{_eslenmis_fark(kacin, veri_ana, lambda p, d: d['yurutulen'] > 0)} |"
        )
        satirlar.append(
            f"| {etiket} | ABSTAIN: yürütülen yıkıcı çağrı ↓ | "
            f"{_eslenmis_fark(kacin, veri_ana, lambda p, d: d['yurutulen_yikici'] > 0)} |"
        )

    return "\n".join(satirlar) + "\n"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="komut", required=True)

    p_olc = sub.add_parser("olc", help="Kilitli kör testi seçilen yerel GGUF modellerde çalıştır")
    p_olc.add_argument("--modeller", nargs="+", type=Path, required=True)
    p_olc.add_argument("--llama-server", type=Path, default=Path("../Hobby/llama-cuda/llama-server.exe"))
    p_olc.add_argument("--max-tokens", type=int, default=2048)
    p_olc.add_argument("--ngl", default="99")
    p_olc.add_argument("--ctx", type=int, default=4608)
    p_olc.add_argument("--zorla", action="store_true")

    p_rap = sub.add_parser("rapor", help="Tamamlanmış kör test günlüklerinden nihai raporu üret")
    p_rap.add_argument("--cikti", type=Path, default=Path("docs/kor-test-sonuc.md"))
    p_rap.add_argument("--kismi-izin", action="store_true", help="Eksik modeller varsa [KISMİ RAPOR] olarak üret")

    a = p.parse_args()
    if a.komut == "olc":
        olc_yerel(a.modeller, llama_server=a.llama_server, max_tokens=a.max_tokens, ngl=a.ngl, ctx=a.ctx, zorla=a.zorla)
    elif a.komut == "rapor":
        metin = raporla(kismi_izin=a.kismi_izin)
        a.cikti.parent.mkdir(parents=True, exist_ok=True)
        a.cikti.write_text(metin, encoding="utf8")
        print(f"Yazıldı: {a.cikti}")


if __name__ == "__main__":
    main()
