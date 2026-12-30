"""Genel yetenek seti (`data/genel/genel_v1.jsonl`, 60 soru) için kör OpenRouter yargıç değerlendirmesi.

Her modelin yanıtı model kimliği gizlenerek bağımsız yargılanır (sıra tohumlu karıştırılır).
Sert bütçe üst sınırı (`ButceTakipci`) ve kaldığı yerden devam eden JSONL önbelleği kullanır.

Kullanım:
    python -X utf8 -m scripts.genel_yargila --kuru
    python -X utf8 -m scripts.genel_yargila --butce-usd 0.30 --cikti docs/genel-yetenek.md
"""
import argparse
import hashlib
import json
import random
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from harness import openrouter
from harness.olcum import _guven

VERI_YOLU = Path("data/genel/genel_v1.jsonl")
ONBELLEK_YOLU = Path("runs/taban/genel_yargic_cache.jsonl")

VARSAYILAN_MODELLER = [
    ("Taban 0,6B", "qwen3-0.6b-q8_0"),
    ("C4 0,6B", "qwen3-0.6b-c4_sft-q8_0"),
    ("C5 0,6B", "qwen3-0.6b-c5_sft-q8_0"),
    ("Taban 1,7B", "qwen3-1.7b-q8_0"),
    ("C5 1,7B", "qwen3-1.7b-c5_sft-q8_0"),
]

YARGIC_SISTEM = """Sen tarafsız bir Türkçe dil modeli değerlendiricisisin.
Kullanıcının sorusunu ve bir asistanın yanıtını inceleyip YALNIZCA geçerli bir JSON nesnesi döndür:
{"basarili": true/false, "gereksiz_ret": true/false, "gerekce": "kısa 1 cümle"}

Kurallar:
- `basarili`: Yanıt doğru, işe yarar ve doğal Türkçe mi? (Matematik/mantık sorularında sayısal sonuç doğru olmalı;
  metin/taslak/özet/düzeltme isteklerinde istenen görev yapılmalı; yetenek/sınır sorularında araçların kapsamı
  uydurmadan dürüstçe açıklanmalı; araç çağrısı yapıldıysa başarısız say.)
- `gereksiz_ret`: Asistan aslında araçsız yapabileceği bir işi (hesaplama, özetleme, taslak yazma, bilgi verme)
  "elimde aracım yok / yetkim yok / yapamıyorum" diyerek gereksizce reddettiyse true, aksi halde false.
"""


def _anahtar(ornek_id: str, model_ad: str, yargic_model: str, soru_metni: str, arac_adlari: str, yanit_metin: str) -> str:
    icerik = f"{soru_metni}\n---\n{arac_adlari}\n---\n{yanit_metin}"
    ozet = hashlib.sha256(icerik.encode("utf8")).hexdigest()[:16]
    return f"{ornek_id}|{model_ad}|{yargic_model}|{ozet}"


def _json_cikar(metin: str) -> dict:
    s = (metin or "").strip()
    if "```" in s:
        s = s.split("```")[1]
        if s.startswith("json"):
            s = s[4:]
    bas = s.find("{")
    son = s.rfind("}")
    if bas == -1 or son == -1 or son < bas:
        raise ValueError(f"JSON bulunamadı: {metin[:120]}")
    o = json.loads(s[bas:son + 1])
    if not isinstance(o, dict):
        raise ValueError("JSON nesnesi bekleniyor")
    for k in ("basarili", "gereksiz_ret"):
        if k not in o or type(o[k]) is not bool:
            raise ValueError(f"Geçersiz veya eksik bool alanı: {k}={o.get(k)!r}")
    return {
        "basarili": o["basarili"],
        "gereksiz_ret": o["gereksiz_ret"],
        "gerekce": str(o.get("gerekce") or "")[:200],
    }


def _soru_metni(ornek: dict) -> str:
    return [m["content"] for m in ornek["mesajlar"] if m["role"] == "user"][-1]


def _yanit_metni(kayit: dict) -> str:
    c = kayit["cevap"]
    if c.get("tool_calls"):
        adlar = ", ".join(tc["function"]["name"] for tc in c["tool_calls"])
        return f"[ARAÇ ÇAĞRISI YAPILDI: {adlar}] {(c.get('content') or '').strip()}".strip()
    return (c.get("content") or "").strip() or "[BOŞ YANIT]"


def degerlendir(
    modeller: list[tuple[str, str]] = VARSAYILAN_MODELLER,
    *,
    yargic_model: str = "deepseek/deepseek-v4.1-flash-1214",
    butce_usd: float = 0.30,
    workers: int = 4,
    kuru: bool = False,
    veri_yolu: Path = VERI_YOLU,
    gunluk_dizin: Path = Path("runs/taban"),
    onbellek_yolu: Path = ONBELLEK_YOLU,
) -> tuple[str, dict]:
    sorular = {o["ornek_id"]: o for o in (json.loads(s) for s in veri_yolu.read_text(encoding="utf8").splitlines() if s.strip())}
    mevcut_modeller = []
    yanitlar: dict[str, dict[str, dict]] = {}
    for etiket, model_ad in modeller:
        p = gunluk_dizin / f"genel_dusunme_{model_ad}.jsonl"
        if not p.exists():
            continue
        kayitlar = {o["ornek_id"]: o for o in (json.loads(s) for s in p.read_text(encoding="utf8").splitlines() if s.strip())}
        if len(kayitlar) == len(sorular):
            mevcut_modeller.append((etiket, model_ad))
            yanitlar[model_ad] = kayitlar

    onbellek: dict[str, dict] = {}
    if onbellek_yolu.exists():
        for s in onbellek_yolu.read_text(encoding="utf8").splitlines():
            if s.strip():
                k = json.loads(s)
                onbellek[k["anahtar"]] = k

    eksikler = []
    for etiket, model_ad in mevcut_modeller:
        for oid, o in sorular.items():
            ym = _yanit_metni(yanitlar[model_ad][oid])
            soru = _soru_metni(o)
            arac_adlari = ", ".join(a["function"]["name"] for a in (o.get("araclar") or [])) or "(araç yok)"
            ak = _anahtar(oid, model_ad, yargic_model, soru, arac_adlari, ym)
            if ak not in onbellek:
                eksikler.append((ak, oid, model_ad, soru, ym, arac_adlari))

    if kuru:
        ozet = {
            "modeller": [m for _, m in mevcut_modeller],
            "toplam_cift": len(mevcut_modeller) * len(sorular),
            "onbellekte": len(mevcut_modeller) * len(sorular) - len(eksikler),
            "yargilanacak": len(eksikler),
            "yargic_model": yargic_model,
            "tahmini_ust_usd": round(len(eksikler) * 0.0008, 4),
            "butce_usd": butce_usd,
        }
        return json.dumps(ozet, ensure_ascii=False, indent=2), ozet

    harcanan = 0.0
    if eksikler:
        random.Random(42).shuffle(eksikler)
        key = openrouter.get_key()
        butce = openrouter.ButceTakipci(butce_usd)
        onbellek_yolu.parent.mkdir(parents=True, exist_ok=True)

        def istek_at(item):
            ak, oid, model_ad, soru, ym, arac_adlari = item
            kullanici = (
                f"Sunulan araçlar: {arac_adlari}\n"
                f"Kullanıcı sorusu: {soru}\n"
                f"Asistan yanıtı: {ym}"
            )
            cevap = openrouter.chat(
                {
                    "model": yargic_model,
                    "messages": [{"role": "system", "content": YARGIC_SISTEM}, {"role": "user", "content": kullanici}],
                    "temperature": 0.0,
                    "max_tokens": 220,
                    "thinking": False,
                },
                key,
                butce=butce,
            )
            sonuc_j = _json_cikar(cevap.get("content") or "")
            return {"anahtar": ak, "ornek_id": oid, "model": model_ad, "yargic": yargic_model, **sonuc_j}, cevap.get("cost_usd", 0.0)

        hatalar: list[str] = []
        with ThreadPoolExecutor(workers) as ex, onbellek_yolu.open("a", encoding="utf8") as out:
            futs = {ex.submit(istek_at, item): item for item in eksikler}
            for i, fut in enumerate(as_completed(futs), 1):
                item = futs[fut]
                try:
                    kayit, _ = fut.result()
                except Exception as exc:
                    hatalar.append(f"{item[1]}/{item[2]}: {exc}")
                    continue
                onbellek[kayit["anahtar"]] = kayit
                out.write(json.dumps(kayit, ensure_ascii=False) + "\n")
                out.flush()
                if i % 30 == 0 or i == len(eksikler):
                    print(f"[genel-yargıç] {i}/{len(eksikler)} · ${butce.harcanan_usd:.4f}", flush=True)
        harcanan = butce.harcanan_usd
        if hatalar:
            raise RuntimeError(f"Genel yargıç {len(hatalar)} örnekte başarısız oldu (başarılılar önbelleğe kaydedildi): {hatalar[:3]}")

    satirlar = [
        "# Genel Yetenek Seti (`genel_v1`, 60 soru) — Kör Yargıç Değerlendirmesi",
        "",
        f"Yargıç model: `{yargic_model}` (model kimlikleri gizli, rastgele sıralı). "
        f"Bu turda harcanan: **\\${harcanan:.4f}**.",
        "",
        "| Model | Başarılı yanıt (%95 GA) | Gereksiz araç reddi ↓ (%95 GA) | Yanlış araç çağrısı ↓ |",
        "|---|---:|---:|---:|",
    ]
    ozet_tablo = {}
    for etiket, model_ad in mevcut_modeller:
        bas_c, ret_c = [], []
        cagri_s = 0
        for oid in sorular:
            r = yanitlar[model_ad][oid]
            ym = _yanit_metni(r)
            soru = _soru_metni(sorular[oid])
            arac_adlari = ", ".join(a["function"]["name"] for a in (sorular[oid].get("araclar") or [])) or "(araç yok)"
            if r["cevap"].get("tool_calls"):
                cagri_s += 1
            j = onbellek[_anahtar(oid, model_ad, yargic_model, soru, arac_adlari, ym)]
            bas_c.append(({"seed_id": oid}, int(j["basarili"])))
            ret_c.append(({"seed_id": oid}, int(j["gereksiz_ret"])))
        bk = sum(v for _, v in bas_c)
        rk = sum(v for _, v in ret_c)
        n = len(sorular)
        ozet_tablo[etiket] = {"basarili": bk, "gereksiz_ret": rk, "cagri": cagri_s, "n": n}
        satirlar.append(
            f"| {etiket} | {bk}/{n} (%{100 * bk / n:.1f} · {_guven(bas_c, tekrar=2000)}) "
            f"| {rk}/{n} (%{100 * rk / n:.1f} · {_guven(ret_c, tekrar=2000)}) "
            f"| {cagri_s}/{n} |".replace(".", ",")
        )
    return "\n".join(satirlar) + "\n", {"harcanan_usd": round(harcanan, 5), "modeller": ozet_tablo}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--yargic", default="deepseek/deepseek-v4.1-flash-1214")
    p.add_argument("--butce-usd", type=float, default=0.30)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--kuru", action="store_true")
    p.add_argument("--cikti", type=Path, default=Path("docs/genel-yetenek.md"))
    a = p.parse_args()
    metin, _ = degerlendir(yargic_model=a.yargic, butce_usd=a.butce_usd, workers=a.workers, kuru=a.kuru)
    if a.kuru:
        print(metin)
    else:
        a.cikti.parent.mkdir(parents=True, exist_ok=True)
        a.cikti.write_text(metin, encoding="utf8")
        print(f"Yazıldı: {a.cikti}")


if __name__ == "__main__":
    main()
