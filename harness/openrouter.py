"""OpenRouter API istemcisi: yeniden deneme, maliyet takibi ve sert bütçe üst sınırı.

Anahtar proje kökündeki git dışı `.env` dosyasından (`OPENROUTER_KEY` veya `OPENROUTER_API_KEY`)
okunur. Anahtar hiçbir çıktıya, loga veya hata mesajına yazılmaz.
"""
import os
import threading
import time
from pathlib import Path

from dotenv import load_dotenv

BASE_URL = "https://openrouter.ai/api/v1"
ROOT = Path(__file__).resolve().parent.parent

# Muhafazakâr varsayılan token fiyatları (USD / 1M token): yanıt `usage.cost` vermezse yedek hesap.
VARSAYILAN_FIYAT = (0.50, 2.00)  # (girdi, çıktı)


class OpenRouterHata(Exception):
    pass


class ButceAsildi(OpenRouterHata):
    pass


class ButceTakipci:
    """Eşzamanlı işçiler arasında toplam harcama ve uçuş-içi rezervasyonları takip eder.

    Not: Sağlayıcı nihai maliyeti yanıt dönene kadar kesinleştirmediğinden, bu mekanizma
    muhafazakâr istek-öncesi rezervasyonla eşzamanlı bütçe taşmasını engeller.
    """

    def __init__(self, ust_sinir_usd: float):
        self.ust_sinir_usd = max(0.0, float(ust_sinir_usd))
        self.harcanan_usd = 0.0
        self.rezerve_usd = 0.0
        self._kilit = threading.Lock()

    def kontrol(self, ek_tahmin_usd: float = 0.0) -> None:
        with self._kilit:
            toplam = self.harcanan_usd + self.rezerve_usd + max(0.0, float(ek_tahmin_usd))
            if (ek_tahmin_usd > 0 and toplam > self.ust_sinir_usd) or (
                ek_tahmin_usd == 0 and (self.harcanan_usd + self.rezerve_usd) >= self.ust_sinir_usd
            ):
                raise ButceAsildi(
                    f"Bütçe sınırı yetersiz: harcanan=${self.harcanan_usd:.4f}, "
                    f"rezerve=${self.rezerve_usd:.4f}, tahmin=${ek_tahmin_usd:.4f}, sınır=${self.ust_sinir_usd:.4f}"
                )

    def rezerve_et(self, tahmin_usd: float) -> float:
        t = max(0.0, float(tahmin_usd))
        with self._kilit:
            if (self.harcanan_usd + self.rezerve_usd + t) > self.ust_sinir_usd or (
                self.harcanan_usd + self.rezerve_usd >= self.ust_sinir_usd
            ):
                raise ButceAsildi(
                    f"Bütçe sınırı aşıldı: harcanan=${self.harcanan_usd:.4f}, "
                    f"rezerve=${self.rezerve_usd:.4f}, yeni=${t:.4f}, sınır=${self.ust_sinir_usd:.4f}"
                )
            self.rezerve_usd += t
            return t

    def kapat(self, rezerve_edilen: float, gercek_usd: float) -> float:
        with self._kilit:
            self.rezerve_usd = max(0.0, self.rezerve_usd - max(0.0, float(rezerve_edilen)))
            self.harcanan_usd += max(0.0, float(gercek_usd))
            return self.harcanan_usd

    def ekle(self, tutar_usd: float) -> float:
        with self._kilit:
            self.harcanan_usd += max(0.0, float(tutar_usd))
            return self.harcanan_usd


def istek_ust_tahmini(govde: dict, fiyat: tuple[float, float] = VARSAYILAN_FIYAT) -> float:
    """Bir /chat/completions isteği için muhafazakâr üst maliyet tahmini (USD)."""
    kar = sum(len(str(m.get("content") or "")) for m in govde.get("messages") or [])
    girdi_tok = max(1, round(kar / 2.5))
    cikti_tok = int(govde.get("max_tokens") or 1000)
    return maliyet_hesapla({"prompt_tokens": girdi_tok, "completion_tokens": cikti_tok}, fiyat)


def get_key() -> str:
    load_dotenv(ROOT / ".env", override=False)
    key = (os.environ.get("OPENROUTER_KEY") or os.environ.get("OPENROUTER_API_KEY") or "").strip()
    if not key:
        raise SystemExit(
            "OPENROUTER_KEY bulunamadı: proje kökündeki .env dosyasına `OPENROUTER_KEY=...` satırını ekle."
        )
    return key


def maliyet_hesapla(usage: dict | None, fiyat: tuple[float, float] = VARSAYILAN_FIYAT) -> float:
    if not isinstance(usage, dict):
        return 0.0
    if isinstance(usage.get("cost"), (int, float)):
        return max(0.0, float(usage["cost"]))
    girdi = float(usage.get("prompt_tokens") or 0)
    cikti = float(usage.get("completion_tokens") or 0)
    return (girdi * fiyat[0] + cikti * fiyat[1]) / 1_000_000.0


def govde_hazirla(payload: dict, provider_order: list[str] | None = None) -> dict:
    """EVREN payload'ını OpenRouter uyumlu hâle getirir (düşünme kapalı, yanıt önbelleği kapalı)."""
    govde = {k: v for k, v in payload.items() if k != "thinking"}
    if payload.get("thinking") is False:
        govde.setdefault("reasoning", {"enabled": False})
    if provider_order:
        govde["provider"] = {
            "order": list(provider_order),
            "allow_fallbacks": True,
            "require_parameters": True,
        }
    return govde


def chat(
    payload: dict,
    key: str,
    *,
    butce: ButceTakipci | None = None,
    provider_order: list[str] | None = None,
    deneme: int = 5,
    zaman_asimi: float = 180.0,
) -> dict:
    """Akışsız /chat/completions. Bütçe dolduysa istek atmadan ButceAsildi yükseltir."""
    import httpx

    govde = govde_hazirla(payload, provider_order=provider_order)
    basliklar = {
        "Authorization": "Bearer " + key,
        "Content-Type": "application/json",
        "X-Title": "tr-toolcall-harness",
        "User-Agent": "kerem-bitirme-harness/0.2",
    }
    son_hata = None
    for i in range(deneme):
        rezerve = butce.rezerve_et(istek_ust_tahmini(govde)) if butce is not None else 0.0
        gercek_tutar = 0.0
        t0 = time.perf_counter()
        try:
            r = httpx.post(BASE_URL + "/chat/completions", json=govde, headers=basliklar, timeout=zaman_asimi)
        except httpx.HTTPError as e:
            son_hata = repr(e)
        else:
            if r.status_code == 200:
                d = r.json()
                msg = d["choices"][0]["message"]
                usage = d.get("usage") or {}
                gercek_tutar = maliyet_hesapla(usage)
                if butce is not None:
                    butce.kapat(rezerve, gercek_tutar)
                    rezerve = 0.0
                return {
                    "content": msg.get("content"),
                    "reasoning": msg.get("reasoning") or msg.get("reasoning_content"),
                    "usage": usage,
                    "cost_usd": round(gercek_tutar, 6),
                    "provider": d.get("provider"),
                    "model_served": d.get("model"),
                    "finish_reason": d["choices"][0].get("finish_reason"),
                    "elapsed_s": round(time.perf_counter() - t0, 2),
                    "headers": {
                        k: v for k, v in r.headers.items()
                        if k.lower().startswith(("x-ratelimit", "openrouter"))
                    },
                }
            son_hata = f"HTTP {r.status_code}: {r.text[:300]}"
            if r.status_code not in (429, 500, 502, 503, 504):
                if butce is not None and rezerve:
                    butce.kapat(rezerve, 0.0)
                break
        finally:
            if butce is not None and rezerve:
                butce.kapat(rezerve, gercek_tutar)
        time.sleep(min(45, 3 * 2 ** i))
    raise OpenRouterHata(son_hata)


def kuru_tahmin(tohumlar: list[dict], payload_fn, model: str, fiyat: tuple[float, float] = VARSAYILAN_FIYAT) -> dict:
    """API isteği atmadan tohum başına tahmini token ve USD maliyetini hesaplar."""
    toplam_kar = 0
    for t in tohumlar:
        p = payload_fn(t, model)
        toplam_kar += sum(len(m.get("content") or "") for m in p["messages"])
    # Türkçe için muhafazakâr: ~3.2 karakter ≈ 1 token, ortalama çıktı ≈ 320 token
    tahmini_girdi = round(toplam_kar / 3.2)
    tahmini_cikti = len(tohumlar) * 320
    tutar = maliyet_hesapla({"prompt_tokens": tahmini_girdi, "completion_tokens": tahmini_cikti}, fiyat)
    return {
        "tohum": len(tohumlar),
        "tahmini_girdi_token": tahmini_girdi,
        "tahmini_cikti_token": tahmini_cikti,
        "tahmini_maliyet_usd": round(tutar, 4),
        "varsayilan_fiyat_1m": {"girdi_usd": fiyat[0], "cikti_usd": fiyat[1]},
    }
