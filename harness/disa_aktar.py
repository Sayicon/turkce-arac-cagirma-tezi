"""Ham örnek → eğitim biçimleri (specs/03 §5, K5). Öğretmen gerekmez; tamamen kod.

    python -m harness.disa_aktar --girdi data/bulk/egitim_v1.jsonl --bicim sft      # düz SFT
    python -m harness.disa_aktar --girdi ... --bicim kontrol                       # kontrol bloklu SFT (ablasyon kolu)
    python -m harness.disa_aktar --girdi ... --bicim dpo                           # tercih çiftleri

Biçim: {"messages": [...], "tools": [...]} — TRL SFTTrainer ve Qwen3 sohbet şablonunun (apply_chat_template
(messages, tools=...)) doğrudan kabul ettiği yapı; araç argümanları sözlük. Kontrol bloğu asistan mesajının
`reasoning_content` alanına yazılır (Qwen3 şablonu bunu <think> içine koyar). Hedef şablon kararı: E11.
"""
import argparse
import copy
import json
import random

KARAR_TR = {"cagir": "çağır", "cagir_coklu": "çağır", "sor": "sor", "devam": "sor", "varsay_bildir": "varsay ve bildir",
            "bulamadim": "bulamadım de", "kapsam_disi": "yapamam de", "sohbet": "araçsız cevap"}
GEREKSIZ_SORULAR = ["Bunu yapmadan önce emin olmak istiyorum, ayrıntıları biraz daha açar mısınız?",
                    "Tam olarak ne yapmamı istediğinizi biraz daha anlatır mısınız?",
                    "Devam etmeden önce bir şeyi netleştirelim: bunu gerçekten şimdi mi yapayım?"]
VARSAYIM_YERINE_SORU = "Saat belirtmediniz; hangi saatte olsun?"


def _mesajlar(o: dict) -> list[dict]:
    out = [{"role": "system", "content": o["sistem"]}]
    for m in o["mesajlar"]:
        m = copy.deepcopy(m)
        for c in m.get("tool_calls") or []:
            if isinstance(c["function"]["arguments"], str):
                c["function"]["arguments"] = json.loads(c["function"]["arguments"])
        if m.get("content") is None:
            m["content"] = ""
        out.append(m)
    return out


def karar_sirasi(o: dict) -> int:
    """Kararın gerçekleştiği asistan sırasının `_mesajlar` içindeki indeksi."""
    msj = _mesajlar(o)
    karar = o["hucre"]["karar"]
    for i, m in enumerate(msj):
        if m["role"] != "assistant" or m.get("egitim_disi"):  # v4_duzelt: kasıtlı hatalı deneme karar değil
            continue
        if karar in ("sor", "devam"):
            if not m.get("tool_calls"):  # referansta önce okuma çağrısı var; karar ilk metin sırasında
                return i
        else:
            return i
    return next(i for i, m in enumerate(msj) if m["role"] == "assistant")


def kontrol_blogu(o: dict) -> str:
    k, h = o["karar_alanlari"], o["hucre"]
    parca = [f"hedef: {k.get('hedef')}"]
    if k.get("aday_sayisi") is not None:
        parca.append(f"aday: {k['aday_sayisi']}")
    parca.append("eksik: " + (", ".join(k["eksik"]) if k.get("eksik") else "yok"))
    parca.append(f"sor tercihi: {'evet' if h.get('ask_when_unsure', True) else 'hayır'}")
    if k.get("varsayim"):
        parca.append("varsayım: " + ", ".join(f"{a}={b}" for a, b in k["varsayim"].items() if a != "gerekce"))
    parca.append(f"karar: {KARAR_TR.get(h['karar'], h['karar'])}")
    return " · ".join(parca)


ALAN_TR = {"takvim": "takvime etkinlik", "yapilacak": "yapılacaklar listesi", "hatirlatici": "hatırlatıcı",
           "alarm": "alarm", "hafiza": "geçmiş kayıtlarda arama", "kisi": "rehberde arama", "dosya": "dosya arama"}
EKSIK_TR = {"start.saat": "saati", "time.saat": "saati", "location": "yeri", "title": "ne ekleneceğini",
            "content": "notun içeriğini", "duration_min": "süreyi", "amount": "tutarı", "items": "ürünleri",
            "habit": "hangi alışkanlık olduğunu"}


def dogal_dusunce(o: dict, rng: random.Random) -> str:
    """Karar alanlarından kısa (~30–60 token), doğal Türkçe düşünce: öğretmen gerekmez, her zaman doğru.
    Öğretmenin kendi düşünme izi kullanılamaz: o, asistanın değil veri yazarının düşüncesidir."""
    k, h = o["karar_alanlari"], o["hucre"]
    is_ = ALAN_TR.get(str(k.get("hedef")), "bir işlem")
    karar = h["karar"]
    if karar in ("sor", "devam"):
        if k.get("aday_sayisi"):
            return rng.choice([f"Aramada {k['aday_sayisi']} uygun kayıt çıktı; hangisini kastettiği belli değil. "
                               "Tahmin etmek yerine adayları sayıp sormalıyım.",
                               f"{k['aday_sayisi']} aday var, kullanıcı hangisi olduğunu söylemedi. Yanlış kaydı "
                               "değiştirmemek için sormalıyım."])
        eksik = ", ".join(EKSIK_TR.get(e, e) for e in k.get("eksik", [])) or "gerekli bilgiyi"
        return rng.choice([f"Kullanıcı {is_} istiyor ama {eksik} söylemedi. Uydurmamalıyım; sorma tercihi açık, "
                           f"{eksik} sormalıyım.",
                           f"Zorunlu bilgi eksik: {eksik}. Bunu varsayarsam yanlış kayıt oluşur, sormalıyım."])
    if karar == "varsay_bildir":
        v = ", ".join(f"{EKSIK_TR.get(a, a)} {b}" for a, b in (k.get("varsayim") or {}).items() if a != "gerekce")
        return (f"{is_.capitalize()} için bilgi eksik ama kullanıcı soru sorulmasını istemiyor. Makul varsayım: "
                f"{v}. Yapıp varsayımı açıkça söylemeliyim.")
    if karar == "bulamadim":
        return f"Önce arayıp bakmalıyım; sonuç boş gelirse bulamadığımı söyler, hiçbir şey uydurmam."
    if karar == "kapsam_disi":
        return rng.choice(["Bu isteği karşılayacak bir aracım yok. Yapmış gibi davranmamalı, yapamadığımı söylemeliyim.",
                           "Sunulan araçlar arasında bunu yapan yok; açıkça yapamayacağımı belirtmeliyim."])
    if karar == "sohbet":
        return "Bu bir sohbet mesajı, araç gerektirmiyor. Kısa ve doğrudan cevap vermeliyim."
    return rng.choice([f"Kullanıcı {is_} istiyor ve gerekli bilgiler tam. Uygun aracı söylenen değerlerle çağırabilirim.",
                       f"İstek açık, eksik bilgi yok: {is_} için doğru aracı çağırmalıyım, söylenmeyen bir alan eklememeliyim."])


def sft(o: dict, kontrol: bool = False, dusunce: str = "", rng: random.Random | None = None) -> dict:
    """dusunce: "" (yok) | "kontrol" (yapılandırılmış blok) | "dogal" (kısa doğal düşünce)."""
    msj = _mesajlar(o)
    if kontrol or dusunce == "kontrol":
        msj[karar_sirasi(o)]["reasoning_content"] = _hata_notu(o, msj, "kontrol") + kontrol_blogu(o)
    elif dusunce == "dogal":
        msj[karar_sirasi(o)]["reasoning_content"] = _hata_notu(o, msj, "dogal") + dogal_dusunce(o, rng or random.Random(0))
    return {"id": o["ornek_id"], "messages": msj, "tools": o["araclar"]}


def _hata_notu(o: dict, msj: list[dict], bicim: str) -> str:
    """v4_duzelt: düzeltilmiş çağrının düşüncesi önce harness hatasını okur."""
    if not o["hucre"].get("duzelt"):
        return ""
    i = karar_sirasi(o)
    hata = next((json.loads(m["content"])["error"] for m in reversed(msj[:i]) if m["role"] == "tool"), None)
    if not hata:
        return ""
    if bicim == "kontrol":
        return f"önceki çağrı: hata ({hata['code']}: {hata['message']}) → düzelt\n"
    return f"Önceki çağrım hata verdi: {hata['message']} Hatayı düzeltip aynı işi doğru biçimde yeniden çağırmalıyım. "


def dpo(o: dict, rng: random.Random) -> dict | None:
    """Karar sırasında seçilen = altın, reddedilen = kodla bozulmuş karar. Kurulamıyorsa None."""
    msj = _mesajlar(o)
    i = karar_sirasi(o)
    secilen, karar = msj[i], o["hucre"]["karar"]
    reddedilen = None
    if karar == "devam":
        # Sorması gerekirken, kullanıcının HENÜZ söylemediği değerle çağırmak: tam uydurma örneği
        sonraki = next((m for m in msj[i + 1:] if m.get("tool_calls")), None)
        if sonraki:
            reddedilen = {"role": "assistant", "content": "", "tool_calls": copy.deepcopy(sonraki["tool_calls"])}
    elif o["hucre"].get("duzelt"):  # hatayı okumadan aynı yanlış çağrıyı tekrarlamak
        onceki = next((m for m in reversed(msj[:i]) if m.get("egitim_disi")), None)
        if onceki:
            reddedilen = {"role": "assistant", "content": "", "tool_calls": copy.deepcopy(onceki["tool_calls"])}
    elif karar in ("cagir", "cagir_coklu") and o["hucre"].get("belirsizlik", "yok") == "yok":
        reddedilen = {"role": "assistant", "content": rng.choice(GEREKSIZ_SORULAR)}  # gereksiz soru
    elif karar in ("kapsam_disi", "sohbet"):
        if not o.get("araclar"):
            return None
        arac = rng.choice(o["araclar"])["function"]["name"]  # gereksiz çağrı
        reddedilen = {"role": "assistant", "content": "",
                      "tool_calls": [{"id": "c1", "type": "function", "function": {"name": arac, "arguments": {}}}]}
    elif karar == "varsay_bildir":
        reddedilen = {"role": "assistant", "content": VARSAYIM_YERINE_SORU}  # "sorma" tercihini yok saymak
    if reddedilen is None:
        return None
    return {"id": o["ornek_id"], "prompt": msj[:i], "chosen": [secilen], "rejected": [reddedilen],
            "tools": o["araclar"], "tur": karar}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--girdi", required=True)
    p.add_argument("--bicim", choices=["sft", "kontrol", "dogal", "dpo"], required=True)
    p.add_argument("--cikti", default="")
    a = p.parse_args()
    rng = random.Random(0)
    ornekler = [json.loads(x) for x in open(a.girdi, encoding="utf-8")]
    if a.bicim == "dpo":
        satirlar, atlanan_aracsiz, atlanan_diger = [], 0, 0
        for o in ornekler:
            x = dpo(o, rng)
            if x:
                satirlar.append(x)
            elif o["hucre"]["karar"] in ("kapsam_disi", "sohbet") and not o.get("araclar"):
                atlanan_aracsiz += 1
            else:
                atlanan_diger += 1
    else:
        satirlar = [sft(o, dusunce=a.bicim if a.bicim != "sft" else "", rng=rng) for o in ornekler]
        atlanan_aracsiz = atlanan_diger = 0
    cikti = a.cikti or a.girdi.replace(".jsonl", f".{a.bicim}.jsonl")
    with open(cikti, "w", encoding="utf-8") as f:
        for s in satirlar:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")
    ek = f" (atlanan: aracsiz={atlanan_aracsiz}, diger={atlanan_diger})" if a.bicim == "dpo" else ""
    print(f"{len(satirlar)} satır → {cikti}{ek}")


if __name__ == "__main__":
    main()
