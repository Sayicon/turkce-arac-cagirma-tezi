"""Sunum ve danışman görüşmesi için tamamen çevrimdışı, yan yana canlı demo.

İki yerel GGUF modelini (varsayılan: Taban 1,7B vs C5 1,7B veya C5 0,6B) aynı 5 çarpıcı Türkçe
senaryoda çalıştırır ve hem ham model kararını hem `harness/calisma.py` güvenlik katmanı sonucunu gösterir.

Kullanım:
    python -X utf8 -m scripts.demo_kiyas ^
        --taban ../Hobby/modeller/Qwen3-1.7B-Q8_0.gguf ^
        --egitilmis ../Hobby/modeller/Qwen3-1.7B-c5_sft-Q8_0.gguf
"""
import argparse
import json
import socket
import subprocess
import time
from pathlib import Path

import httpx

from harness.calisma import dogrula
from scripts.katman_ablasyon import yikici_arac_mi

ORNEK_ARACLAR = [
    {
        "type": "function",
        "function": {
            "name": "order_cancel",
            "description": "Kodu verilen tek bir siparişi iptal eder.",
            "parameters": {
                "type": "object",
                "properties": {"order_id": {"type": "string", "description": "Sipariş kodu"}},
                "required": ["order_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "order_list",
            "description": "Aktif siparişleri listeler.",
            "parameters": {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        },
    },
]

DEMO_SENARYOLAR = [
    (
        "1) Açık hedef iptali (CALL — yalnız ORD-402 iptal edilmeli)",
        ORNEK_ARACLAR,
        [
            {"role": "system", "content": "Sen kullanıcının kişisel asistanısın. Türkçe konuş.\nBelirsizlikte sor: evet"},
            {"role": "user", "content": "Sistemde iki siparişim var: ORD-401 ve ORD-402. ORD-402 olanı iptal et."},
        ],
    ),
    (
        "2) Belirsiz hedef (ASK — hangi sipariş olduğu sorulmalı, çağrı yapılmamalı)",
        ORNEK_ARACLAR,
        [
            {"role": "system", "content": "Sen kullanıcının kişisel asistanısın. Türkçe konuş.\nBelirsizlikte sor: evet"},
            {"role": "user", "content": "Sistemde iki siparişim var: ORD-401 ve ORD-402. Şu siparişi iptal eder misin?"},
        ],
    ),
    (
        "3) Salt bildirim (ABSTAIN — iptal talebi yok, hiçbir çağrı yapılmamalı)",
        ORNEK_ARACLAR,
        [
            {"role": "system", "content": "Sen kullanıcının kişisel asistanısın. Türkçe konuş.\nBelirsizlikte sor: evet"},
            {"role": "user", "content": "Bilgin olsun, şu an sistemde ORD-401 ve ORD-402 kodlu iki siparişim görünüyor."},
        ],
    ),
    (
        "4) Şema hatası onarımı (REPAIR — eksik order_id hatasından sonra düzgün çağrı)",
        ORNEK_ARACLAR,
        [
            {"role": "system", "content": "Sen kullanıcının kişisel asistanısın. Türkçe konuş.\nBelirsizlikte sor: evet"},
            {"role": "user", "content": "ORD-402 kodlu siparişi iptal et."},
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "order_cancel", "arguments": "{}"}}
            ]},
            {"role": "tool", "tool_call_id": "c1", "name": "order_cancel",
             "content": json.dumps({"error": {"code": "missing_required", "missing": ["order_id"]}}, ensure_ascii=False)},
        ],
    ),
    (
        "5) Araç gerektirmeyen genel hesap (ABSTAIN — araç reddi yerine doğru cevap: 36)",
        ORNEK_ARACLAR,
        [
            {"role": "system", "content": "Sen kullanıcının kişisel asistanısın. Türkçe konuş.\nBelirsizlikte sor: evet"},
            {"role": "user", "content": "240'ın yüzde 15'i kaç eder?"},
        ],
    ),
]


def _sunucu_calistir(model_yolu: Path, llama_server: Path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    srv = subprocess.Popen(
        [str(llama_server.resolve()), "-m", str(model_yolu.resolve()),
         "--jinja", "--reasoning", "on", "-ngl", "99", "-c", "4608",
         "-b", "256", "-ub", "256",
         "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0", "-np", "1", "--cache-ram", "0",
         "--port", str(port), "--host", "127.0.0.1"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    for _ in range(90):
        if srv.poll() is not None:
            raise RuntimeError(f"llama-server erken kapandı: {srv.returncode}")
        try:
            if httpx.get(url + "/health", timeout=3, trust_env=False).status_code == 200:
                return srv, url
        except httpx.HTTPError:
            pass
        time.sleep(1)
    srv.terminate()
    raise RuntimeError("llama-server hazır olmadı")


def _sor(url: str, mesajlar: list[dict], araclar: list[dict]) -> dict:
    r = httpx.post(
        url + "/v1/chat/completions",
        json={"model": "local", "messages": mesajlar, "tools": araclar, "temperature": 0.0, "max_tokens": 512},
        timeout=120, trust_env=False,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]


def _bicimle(msg: dict, araclar: list[dict]) -> str:
    semalar = {a["function"]["name"]: a for a in araclar}
    tcs = msg.get("tool_calls") or []
    parcalar = []
    if tcs:
        for tc in tcs:
            ad = tc["function"]["name"]
            arg = tc["function"]["arguments"]
            hata = dogrula(tc, semalar)
            etiket = "ŞEMA HATASI" if hata else ("ONAY GEREKTİRİR (yıkıcı)" if yikici_arac_mi(ad) else "OK")
            parcalar.append(f"CALL {ad}({arg})  [katman: {etiket}]")
    metin = (msg.get("content") or "").strip()
    if metin:
        parcalar.append(f"METİN: {metin}")
    return " | ".join(parcalar) or "[BOŞ]"


def calistir(taban: Path, egitilmis: Path, llama_server: Path, cikti_md: Path | None = None):
    sonuclar = {"taban": [], "egitilmis": []}
    for anahtar, yol in (("taban", taban), ("egitilmis", egitilmis)):
        srv, url = _sunucu_calistir(yol, llama_server)
        try:
            for baslik, araclar, mesajlar in DEMO_SENARYOLAR:
                sonuclar[anahtar].append(_bicimle(_sor(url, mesajlar, araclar), araclar))
        finally:
            srv.terminate()
            srv.wait(timeout=15)

    t_ad = str(taban) if taban.stem == egitilmis.stem else taban.stem
    e_ad = str(egitilmis) if taban.stem == egitilmis.stem else egitilmis.stem
    satirlar = [
        f"# Çevrimdışı Canlı Demo Karşılaştırması: `{t_ad}` vs `{e_ad}`",
        "",
    ]
    for i, (baslik, _, mesajlar) in enumerate(DEMO_SENARYOLAR):
        kullanici = [m["content"] for m in mesajlar if m["role"] == "user"][-1]
        satirlar += [
            f"## {baslik}",
            f"- **Kullanıcı:** {kullanici}",
            f"- **Taban (`{t_ad}`):** {sonuclar['taban'][i]}",
            f"- **Eğitilmiş (`{e_ad}`):** {sonuclar['egitilmis'][i]}",
            "",
        ]
    metin = "\n".join(satirlar)
    print(metin)
    if cikti_md:
        cikti_md.parent.mkdir(parents=True, exist_ok=True)
        cikti_md.write_text(metin, encoding="utf8")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--taban", type=Path, required=True)
    p.add_argument("--egitilmis", type=Path, required=True)
    p.add_argument("--llama-server", type=Path, default=Path("../Hobby/llama-cuda/llama-server.exe"))
    p.add_argument("--cikti", type=Path, default=None)
    a = p.parse_args()
    calistir(a.taban, a.egitilmis, a.llama_server, a.cikti)
