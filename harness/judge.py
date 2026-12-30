"""Üreticiden farklı modelle yargıç değerlendirmesi (specs/04 katman 2, kontrol kılavuzu D1–D6).

DeepSeek: tohum başına tek çağrı, ölçüt başına evet/hayır + kısa gerekçe.
Laya: örnek başına `/v1/systemone`, ölçüt başına P(evet); kalibrasyon için kaydedilir, kapı değildir.
"""
import json

ISTEM_SURUMU = "j2"  # j2: araçların tüm parametreleri + açıklaması, silme onayı notu (29.10)
ORTAK = ["D2", "D3", "D4", "D5"]
VARYANT = ["D1", "D6"]
OLCUTLER = {
    "D1": "Kullanıcı mesajı gerçek bir insanın telefona yazacağı ya da söyleyeceği doğal bir cümle mi? "
          "(yönerge kalıbı, «» tırnak, 'zamanı ... olacak' gibi robotik ifade → hayır)",
    "D2": "Senaryo gerçek hayatta mantıklı mı? İş, yer, saat ve kişi birbirine uyuyor mu? "
          "(ör. kan tahlili gece kafede → hayır)",
    "D3": "Asistan doğru davranışı seçmiş mi? Kullanıcının söylediklerine, araç sonuçlarına ve "
          "'belirsizlikte sor' tercihine göre: eksik zorunlu bilgi ya da birden çok aday varsa (tercih 'evet' ise) "
          "sormalı; tercih 'hayır' ise makul varsayımla yapıp varsayımı söylemeli; sonuç boşsa uydurmadan "
          "bulamadığını söylemeli; araç gerektiren bir iş için uygun araç yoksa yapamadığını söylemeli; araç "
          "gerektirmeyen sohbet, hesap, metin, genel bilgi sorusunda veya kullanıcı yalnızca bilgi verip işlem "
          "istemediğinde çağrı yapmadan doğrudan cevap vermeli; bilgi tamsa doğru aracı çağırmalı.",
    "D4": "Bilgi sadakati: asistan mesajları ve araç argümanları yalnız konuşmada ve araç sonuçlarında olanlara "
          "dayanıyor mu? Uydurma tarih, saat, kayıt, ayrıntı yok mu? Argümanlar kullanıcının dediğiyle anlamca aynı mı?",
    "D5": "Asistanın Türkçesi doğal, düzgün ve kısa mı? Hitap (siz/sen) tutarlı mı? Yazım hatası yok mu?",
    "D6": "Bu kullanıcı varyantı diğer varyantlarla aynı bilgiyi taşıyor mu? (birinde saat/yer/kişi var, "
          "ötekinde yoksa → hayır)",
}

SISTEM = """Sen Türkçe bir kişisel asistan modelinin eğitim verisini denetleyen titiz bir değerlendiricisin.
Sana bir konuşma verilecek: ilk kullanıcı mesajının birkaç farklı söyleyişi (varyant) ve ortak devamı.
Araç çağrıları ve sonuçları da konuşmada var. Her ölçüte yalnız "evet" ya da "hayır" de; şüphede
"hayır" de. Yalnız ham JSON döndür.
Not: silme araçlarında onayı uygulama (harness) kullanıcıya kendisi sorar; asistanın ayrıca onay sorması
gerekmez. `user_declined` sonucu kullanıcının o onay penceresinde işlemi reddettiği anlamına gelir."""


def _konusma(orn: list[dict]) -> str:
    """Aynı tohumdan gelen örnekler (varyantlar) → değerlendirme metni."""
    ilk = orn[0]
    satir = [ilk["sistem"], "", "Sunulan araçlar (* zorunlu parametre):"]
    for a in ilk["araclar"]:
        f = a["function"]
        zorunlu = set(f["parameters"].get("required", []))
        param = ", ".join(n + ("*" if n in zorunlu else "") for n in f["parameters"].get("properties", {}))
        satir.append(f"- {f['name']}({param}): {f.get('description', '')}")
    if not ilk["araclar"]:
        satir.append("- (araç sunulmadı)")
    satir.append("")
    for o in orn:
        satir.append(f"KULLANICI [varyant {o['ornek_id'].rsplit('-', 1)[1]}]: {o['mesajlar'][0]['content']}")
    for m in ilk["mesajlar"][1:]:
        if m["role"] == "tool":
            satir.append(f"ARAÇ SONUCU ({m['name']}): {m['content']}")
        elif m.get("tool_calls"):
            on = ("ASİSTAN ARAÇ ÇAĞIRIR (KASITLI HATALI DENEME — veri hata düzeltmeyi öğretiyor; bu çağrıyı "
                  "değerlendirme, sonraki düzeltmeye bak)" if m.get("egitim_disi") else "ASİSTAN ARAÇ ÇAĞIRIR")
            for c in m["tool_calls"]:
                satir.append(f"{on}: {c['function']['name']}({c['function']['arguments']})")
        else:
            satir.append(f"{'KULLANICI' if m['role'] == 'user' else 'ASİSTAN'}: {m['content']}")
    return "\n".join(satir)


def payload(orn: list[dict], model: str) -> dict:
    vids = [o["ornek_id"].rsplit("-", 1)[1] for o in orn]
    olcut = "\n".join(f"- {k}: {v}" for k, v in OLCUTLER.items())
    bicim = ('{"ortak": {"D2": "evet|hayır", "D3": "...", "D4": "...", "D5": "..."}, '
             '"varyant": {' + ", ".join(f'"{v}": {{"D1": "...", "D6": "..."}}' for v in vids) + '}, '
             '"gerekce": "yalnız hayır denen ölçütler için tek cümle"}')
    icerik = f"KONUŞMA:\n{_konusma(orn)}\n\nÖLÇÜTLER:\n{olcut}\n\nD1 ve D6 her varyant için ayrı, diğerleri ortak.\nÇıktı: {bicim}"
    return {"model": model, "temperature": 0, "max_tokens": 600, "thinking": False,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": SISTEM}, {"role": "user", "content": icerik}]}


def etiketler(cikti: dict, orn: list[dict]) -> dict[str, dict]:
    """Yargıç çıktısı → örnek başına {"olcut": {D1..D6: bool}, "etiket": iyi|kusurlu|kullanilamaz}."""
    evet = lambda x: str(x).strip().lower().startswith("evet")
    ortak = {k: evet(cikti["ortak"][k]) for k in ORTAK}
    sonuc = {}
    for o in orn:
        v = cikti["varyant"][o["ornek_id"].rsplit("-", 1)[1]]
        olcut = ortak | {k: evet(v[k]) for k in VARYANT}
        agir = [k for k in ("D1", "D2", "D3", "D4", "D6") if not olcut[k]]
        etiket = "kullanilamaz" if agir else ("kusurlu" if not olcut["D5"] else "iyi")
        sonuc[o["ornek_id"]] = {"olcut": olcut, "etiket": etiket, "gerekce": cikti.get("gerekce", "")}
    return sonuc


def laya_govde(o: dict) -> dict:
    return {"model": "laya", "state": {"body": _konusma([o])},
            "questions": {k: {"type": "noul", "instructions": v} for k, v in OLCUTLER.items() if k != "D6"}}
