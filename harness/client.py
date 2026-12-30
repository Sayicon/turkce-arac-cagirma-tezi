"""EVREN API istemcisi: istek, SSE, yeniden deneme (429/503), kota başlıklarının loglanması.

Anahtar proje kökündeki git dışı `.env` dosyasından (EVREN_KEY) ya da ortam
değişkeninden okunur; ortam değişkeni tanımlıysa o geçerlidir. Anahtar hiçbir
çıktıya, loga ya da başka dosyaya yazılmaz.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_URL = "https://evren-llmapi.ssyz.org.tr/v1"
ROOT = Path(__file__).resolve().parent.parent


def get_key() -> str:
    load_dotenv(ROOT / ".env", override=False)
    key = os.environ.get("EVREN_KEY", "").strip()
    if not key:
        raise SystemExit("EVREN_KEY bulunamadı: proje kökündeki .env dosyasına `EVREN_KEY=...` satırını ekle.")
    return key


class EvrenHata(Exception):
    pass


KOTA_ESIGI = 500_000  # günlük kalan bunun altına inerse sıfırlamaya kadar bekle (tohum kaybetmemek için)
# Ücretsiz pencere free_until=2026-11-01; bir saat pay bırakılır. Bu andan sonra hiçbir istek atılmaz,
# kota beklemesi de bu anı aşacaksa beklenmez (pencere dışına taşan istek ücretli olabilir).
SON_AN = 1793476800  # 2026-10-31 23:00 TSİ (+03:00), epoch


def _pencere_kontrol(an: float) -> None:
    if an >= SON_AN:
        raise EvrenHata("EVREN ücretsiz penceresi bitti (31.10 23:00 TSİ); istek atılmadı")


def _kota_bekle(basliklar) -> None:
    """Günlük kota bitmek üzereyse sıfırlama anına (x-evren-daily-reset, epoch) kadar uyur.
    Kota bitince istekler 429 ile düşer ve o tohumlar kaybolurdu; beklemek ucuz, kaybetmek değil."""
    import time as _time

    try:
        kalan = int(basliklar.get("x-evren-daily-remaining-tokens", "-1"))
        sifir = int(basliklar.get("x-evren-daily-reset", "0"))
    except ValueError:
        return
    if 0 <= kalan < KOTA_ESIGI and sifir > _time.time():
        _pencere_kontrol(sifir)
        bekle = sifir - _time.time() + 60
        print(f"[kota] kalan {kalan:,} token < {KOTA_ESIGI:,}; sıfırlamaya {bekle / 60:.0f} dk bekleniyor", flush=True)
        _time.sleep(bekle)


def chat(payload: dict, key: str, deneme: int = 7, zaman_asimi: float = 300) -> dict:
    """Akışsız /chat/completions. 429/503/ağ hatasında üstel beklemeyle yeniden dener.

    Dönen sözlük: content, reasoning, usage, finish_reason, elapsed_s, headers (yalnız
    kota/yönlendirme başlıkları). Anahtar hiçbir alana konmaz.
    """
    import time as _time

    import httpx

    basliklar = {"Authorization": "Bearer " + key, "Content-Type": "application/json",
                 "User-Agent": "kerem-bitirme-harness/0.1"}
    son_hata = None
    for i in range(deneme):
        _pencere_kontrol(_time.time())
        t0 = _time.perf_counter()
        try:
            r = httpx.post(BASE_URL + "/chat/completions", json=payload, headers=basliklar, timeout=zaman_asimi)
        except httpx.HTTPError as e:
            son_hata = repr(e)
        else:
            if r.status_code == 200:
                _kota_bekle(r.headers)
                d = r.json()
                msg = d["choices"][0]["message"]
                return {
                    "content": msg.get("content"),
                    "reasoning": msg.get("reasoning") or msg.get("reasoning_content"),
                    "usage": d.get("usage"),
                    "finish_reason": d["choices"][0].get("finish_reason"),
                    "elapsed_s": round(_time.perf_counter() - t0, 2),
                    "headers": {k: v for k, v in r.headers.items()
                                if k.lower().startswith(("x-evren-daily", "x-evren-routed", "x-ratelimit-remaining"))},
                }
            son_hata = f"HTTP {r.status_code}: {r.text[:300]}"
            if r.status_code not in (429, 500, 502, 503, 504):
                break
        _time.sleep(min(45, 3 * 2 ** i))
    raise EvrenHata(son_hata)


def karar(govde: dict, key: str, deneme: int = 5) -> dict:
    """Karar modelleri (laya, clef): POST /v1/systemone, JEV uyumlu protokol."""
    import time as _time

    import httpx

    son_hata = None
    for i in range(deneme):
        try:
            r = httpx.post(BASE_URL + "/systemone", json=govde, timeout=120,
                           headers={"Authorization": "Bearer " + key, "User-Agent": "kerem-bitirme-harness/0.1"})
        except httpx.HTTPError as e:
            son_hata = repr(e)
        else:
            if r.status_code == 200:
                return r.json()
            son_hata = f"HTTP {r.status_code}: {r.text[:300]}"
            if r.status_code not in (429, 500, 502, 503, 504):
                break
        _time.sleep(min(30, 2 * 2 ** i))
    raise EvrenHata(son_hata)
