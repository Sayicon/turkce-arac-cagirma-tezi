"""EVREN ön kontrol: anahtar var mı, şartlar kabul edilmiş mi, modeller ve free_until ne diyor.

Kullanım: .venv/Scripts/python scripts/check_evren.py
Anahtar `.env` dosyasından ya da ortam değişkeninden okunur (harness.client.get_key).
"""
import json
import sys
from datetime import date

import httpx

from harness.client import BASE_URL, get_key


def main():
    key = get_key()
    headers = {"Authorization": "Bearer " + key, "User-Agent": "kerem-bitirme-harness/0.1"}
    with httpx.Client(base_url=BASE_URL, headers=headers, timeout=30) as c:
        terms = c.get("/terms/status")
        print("terms/status:", terms.status_code, terms.text[:200])

        r = c.get("/models")
        print("models:", r.status_code)
        if r.status_code != 200:
            sys.exit(r.text[:500])
        quota = {k: v for k, v in r.headers.items() if k.lower().startswith("x-evren-daily")}
        if quota:
            print("kota:", json.dumps(quota, ensure_ascii=False))

    today = date.today().isoformat()
    for m in r.json().get("data", []):
        free_until = m.get("free_until") or (m.get("pricing") or {}).get("free_until")
        flag = ""
        if free_until:
            flag = "ÜCRETSİZ" if str(free_until)[:10] > today else "ÜCRETSİZLİK BİTMİŞ"
        print(f"  {m.get('id'):<28} free_until={free_until}  pricing={m.get('pricing')}  {flag}")


if __name__ == "__main__":
    main()
