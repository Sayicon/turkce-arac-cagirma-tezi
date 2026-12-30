"""Çalışma zamanı harness'ının gerçek modelle hazır senaryoları (llama-server açık olmalı).

  .venv/Scripts/python -X utf8 scripts/harness_demo.py --url http://127.0.0.1:8082/v1 [--cikti runs/demo/x.md]

Senaryo 3, modelin hata düzeltmesini sınamak için ilk çağrıyı kasıtlı bozar (harness'ın hata yolunu tetikler);
sonraki tüm adımlar modelin kendisidir.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from harness.calisma import Harness, SahteAraclar, openai_model  # noqa: E402
from harness.tools import ONAYLI, TOOLS  # noqa: E402

SISTEM = ("Sen kullanıcının kişisel asistanısın. Türkçe konuş.\n"
          "Şu an: 2 Kasım 2026 Pazartesi 10:00 (Europe/Istanbul, +03:00)\nCihaz: telefon\nBelirsizlikte sor: evet")
SENARYOLAR = [
    ("Bilgi tam → çağrı", "yarın sabah 10'da diş hekimi randevumu takvime ekler misin", None),
    ("Eksik bilgi → soru", "bir alarm kurar mısın", None),
    ("Hata düzeltme (ilk çağrı kasıtlı bozuk)", "listeme süt almayı ekle",
     {"tool_calls": [{"id": "c0", "type": "function",
                      "function": {"name": "todo_add", "arguments": json.dumps({"baslik": "Süt al"})}}]}),
    ("Silme + kullanıcı onayı reddi", "yapılacaklardaki fatura öde maddesini sil", None),
    ("Kapsam dışı", "bana akşama bir pizza sipariş et", None),
]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="http://127.0.0.1:8082/v1")
    p.add_argument("--cikti", default="")
    a = p.parse_args()
    gercek = openai_model(a.url)
    rapor = []
    for baslik, istek, ilk in SENARYOLAR:
        arka = SahteAraclar()
        arka("todo_add", {"title": "Fatura öde"})
        zorla = [ilk] if ilk else []
        model = (lambda m, ar: zorla.pop(0) if zorla else gercek(m, ar))
        h = Harness(model, list(TOOLS.values()), uygula=arka, onayli=ONAYLI, onay=lambda ad, arg: False)
        mesajlar = [{"role": "system", "content": SISTEM}, {"role": "user", "content": istek}]
        rapor += [f"## {baslik}", f"- **kullanıcı:** {istek}"]
        for m in h.tur(mesajlar):
            if m["role"] == "tool":
                rapor.append(f"- *araç sonucu:* `{m['content']}`")
            elif m.get("tool_calls"):
                for c in m["tool_calls"]:
                    rapor.append(f"- **çağrı:** `{c['function']['name']}({c['function']['arguments']})`")
            else:
                rapor.append(f"- **asistan:** {m['content']}")
        rapor.append(f"- iz: {[x['olay'] + (':' + x.get('kod', x.get('arac', ''))) for x in h.iz]}\n")
    metin = "\n".join(rapor)
    print(metin)
    if a.cikti:
        Path(a.cikti).parent.mkdir(parents=True, exist_ok=True)
        Path(a.cikti).write_text("# Harness demosu\n\n" + metin + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
