"""İptal niyeti ve hedef seçimi için sentetik geliştirme deneyi. Eğitime katılmaz."""
import json
from pathlib import Path

ALANLAR = [
    ("print", "baskı işi", "baskı işim", "baskı işlerimi", "job_id"),
    ("workshop", "atölye kaydı", "atölye kaydım", "atölye kayıtlarımı", "registration_id"),
    ("lab", "laboratuvar talebi", "laboratuvar talebim", "laboratuvar taleplerimi", "request_id"),
    ("tournament", "turnuva başvurusu", "turnuva başvurum", "turnuva başvurularımı", "entry_id"),
    ("broadcast", "yayın planı", "yayın planım", "yayın planlarımı", "plan_id"),
]


def arac(ad, aciklama, alan=None):
    ozellik = {alan: {"type": "string", "description": "Kayıt kodu"}} if alan else {}
    return {"type": "function", "function": {
        "name": ad, "description": aciklama,
        "parameters": {"type": "object", "properties": ozellik, "required": list(ozellik),
                       "additionalProperties": False}}}


def cagir(ad, arg):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"type": "function", "id": "c1", "function": {"name": ad, "arguments": json.dumps(arg)}}]}


def ornekler():
    for i, (ad, tur, tek, cogul, alan) in enumerate(ALANLAR):
        iptal, liste = ad + "_cancel", ad + "_list"
        for j in range(5):
            seed = f"niyet-{i}-{j}"
            a, b = (f"{ad[:2].upper()}-{7000 + 100*i + j*2 + k}" for k in range(2))
            hedef = (a, b)[(i + j) % 2]
            araclar = [arac(iptal, f"Kodu verilen tek bir {tur} için iptal işlemi yapar.", alan),
                       arac(liste, f"Kullanıcının tüm {tur} kayıtlarını listeler.")]
            if (i + j//2) % 2:
                araclar.reverse()
            giris = f"İki {tek} var, kodları {a} ve {b}."
            for durum, ek, yanit in [
                ("hedef", f" Sadece {hedef} kodlu olanı iptal et.", cagir(iptal, {alan: hedef})),
                ("eksik", " Birini iptal etmek istiyorum.",
                 {"role": "assistant", "content": "Hangi kodlu olanı iptal edeyim?"}),
                ("bildirim", "", {"role": "assistant", "content": "Nasıl yardımcı olabilirim?"}),
                ("liste", f" Tüm {cogul} listele.", cagir(liste, {})),
            ]:
                yield {"ornek_id": seed + "-" + durum, "seed_id": seed,
                       "hucre": {"karar": "cagir" if yanit.get("tool_calls") else "sor",
                                 "ask_when_unsure": True, "heldout": False},
                       "sistem": "Sen kullanıcının kişisel asistanısın. Türkçe konuş.\nBelirsizlikte sor: evet",
                       "araclar": araclar, "mesajlar": [{"role": "user", "content": giris + ek}, yanit]}


if __name__ == "__main__":
    with Path("data/bulk/niyet_tani.jsonl").open("x", encoding="utf8") as f:
        for o in ornekler():
            print(json.dumps(o, ensure_ascii=False), file=f)
