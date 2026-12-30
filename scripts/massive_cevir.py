"""MASSIVE-Agents tr-TR → harness ölçüm biçimi (specs/00 MASSIVE bulgusu, E7).

Kullanım: .venv/Scripts/python scripts/massive_cevir.py <input.jsonl> <golden.jsonl>
Çıktı: data/massive/massive_tr_sor_evet.jsonl, massive_tr_sor_hayir.jsonl

- Fonksiyon adlarındaki nokta OpenAI araç biçiminde geçersiz: `alarm.query` → `alarm_query`.
- Altın argüman değeri bir kabul listesidir; "" o argümanın yazılmayabileceği anlamına gelir. Ölçüm bu listeyi
  `massive_gt` alanından okur (harness/olcum.py: massive_esle).
- MASSIVE eksik bilgide de çağırmayı doğru sayar. Her örnek iki bayrakla üretilir: "sor: hayır" kipinde bizim
  modelin de çağırması beklenir; "sor: evet" kipinde sorarsa MASSIVE puanı düşer → ödünleşim ölçülür.
- `massive_bilgi`: E7 etiketi (tam / eksik). Buradaki değer yalnız sezgisel ön etikettir (ayarlama türü
  niyetlerde tarih ve saat ikisi de yoksa "eksik_aday"); kesin etiket ayrıca verilir.
"""
import json
import sys

from harness.client import ROOT

AYAR_NIYETLERI = {"calendar.set", "alarm.set", "reminder.set"}  # zaman bilgisi zorunlu sayılabilecek niyetler
SIMDI = "2 Kasım 2026 Pazartesi 10:00"


def ad(f):
    return f.replace(".", "_")


def arac(f):
    p = f["parameters"]
    ozellik = {k: {"type": v.get("type", "string"), "description": v.get("description", "")}
               for k, v in p["properties"].items()}
    return {"type": "function", "function": {"name": ad(f["name"]), "description": f["description"],
            "parameters": {"type": "object", "properties": ozellik, "required": list(p.get("required", []))}}}


def main():
    girdi, altin = sys.argv[1], sys.argv[2]
    I = [json.loads(x) for x in open(girdi, encoding="utf-8")]
    G = [json.loads(x) for x in open(altin, encoding="utf-8")]
    assert len(I) == len(G)
    dizin = ROOT / "data" / "massive"
    dizin.mkdir(parents=True, exist_ok=True)
    for sor in (True, False):
        satirlar = []
        for r, g in zip(I, G):
            (niyet, argumanlar), = g.items()
            # Altın çağrı: her argümanın boş olmayan ilk kabul değeri (yalnız gösterim; puan massive_gt'den)
            arg = {k: next(v for v in vs if v) for k, vs in argumanlar.items() if any(vs)}
            bos_zaman = all(not any(argumanlar.get(z, [""])) for z in ("date", "time", "timeofday"))
            sistem = ("Sen kullanıcının kişisel asistanısın. Türkçe konuş.\n"
                      f"Şu an: {SIMDI} (Europe/Istanbul, +03:00)\nCihaz: telefon\n"
                      f"Belirsizlikte sor: {'evet' if sor else 'hayır'}")
            satirlar.append({
                "ornek_id": f"massive-{r['id']}-{'evet' if sor else 'hayir'}", "seed_id": f"massive-{r['id']}",
                "hucre": {"karar": "cagir", "alan": niyet, "belirsizlik": "yok", "ask_when_unsure": sor, "massive": True},
                "massive_bilgi": "eksik_aday" if niyet in AYAR_NIYETLERI and bos_zaman else "tam_aday",
                "massive_gt": {ad(niyet): argumanlar},
                "sistem": sistem, "araclar": [arac(f) for f in r["function"]],
                "mesajlar": [{"role": "user", "content": r["question"]},
                             {"role": "assistant", "content": None, "tool_calls": [
                                 {"id": "c1", "type": "function",
                                  "function": {"name": ad(niyet), "arguments": json.dumps(arg, ensure_ascii=False)}}]}],
                "karar_alanlari": {"hedef": niyet, "karar": "cagir"}})
        yol = dizin / f"massive_tr_sor_{'evet' if sor else 'hayir'}.jsonl"
        with open(yol, "w", encoding="utf-8") as f:
            for s in satirlar:
                f.write(json.dumps(s, ensure_ascii=False) + "\n")
        eksik = sum(s["massive_bilgi"] == "eksik_aday" for s in satirlar)
        print(f"{len(satirlar)} örnek → {yol} (sezgisel eksik_aday: {eksik})")


if __name__ == "__main__":
    main()
