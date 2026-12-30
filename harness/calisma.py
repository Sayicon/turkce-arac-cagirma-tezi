"""Çalışma zamanı harness'ı: modeli gerçek bir araç döngüsünde koşturur (demo ve uçtan uca ölçüm için).

Güvenlik: model yalnız {"name", "arguments"} üretir; harness bu adı bir izin listesindeki Python fonksiyonuna
eşler. Kabuk, dosya sistemi, ağ, eval/exec yok. Araçlar sahte (bellekte), her çalıştırma tekrarlanabilir.

Döngü: model → (çağrı varsa) şema doğrulaması → geçmezse yapılandırılmış hata (harness/duzelt.py ile aynı biçim)
modele geri döner, model düzeltir. Aynı kullanıcı turunda en çok `azami_hata` (3) hata; aşılırsa araçlar kapatılır
ve model kullanıcıya yapamadığını söyler. Silme araçları (ONAYLI) kullanıcı onayı ister; ret → user_declined.

Demo (llama-server açıkken):
  .venv/Scripts/python -X utf8 -m harness.calisma --url http://127.0.0.1:8082/v1
"""
import argparse
import copy
import itertools
import json

from jsonschema import Draft202012Validator

from harness.duzelt import hata


def dogrula(cagri: dict, semalar: dict[str, dict]) -> dict | None:
    """Model çağrısı → None (geçerli) ya da modele dönecek hata. Kodlar: unknown_tool, invalid_json,
    missing_argument, unexpected_argument, invalid_argument."""
    ad = cagri["function"]["name"]
    if ad not in semalar:
        return hata("unknown_tool", f"Böyle bir araç yok: '{ad}'.")
    arg = cagri["function"].get("arguments", {})
    if isinstance(arg, str):
        try:
            arg = json.loads(arg)
        except json.JSONDecodeError:
            return hata("invalid_json", "Argümanlar geçerli bir JSON nesnesi değil.")
    if not isinstance(arg, dict):
        return hata("invalid_json", "Argümanlar bir JSON nesnesi olmalı.")
    p = semalar[ad]["function"]["parameters"]
    ozellik = p.get("properties", {})
    for alan in p.get("required", []):
        if alan not in arg:
            return hata("missing_argument", f"Zorunlu alan eksik: '{alan}'.", field=alan)
    for alan in arg:  # şemada additionalProperties olmasa da bilinmeyen alan reddedilir
        if alan not in ozellik:
            return hata("unexpected_argument", f"Bilinmeyen alan: '{alan}'. Geçerli alanlar: {', '.join(ozellik)}.",
                        field=alan)
    for e in Draft202012Validator(p).iter_errors(arg):
        alan = e.path[0] if e.path else None
        if e.validator == "enum" and alan:
            return hata("invalid_argument", f"'{alan}' şunlardan biri olmalı: {', '.join(map(str, e.validator_value))}.",
                        field=alan)
        if e.validator == "type" and alan:
            return hata("invalid_argument", f"'{alan}' alanı {e.validator_value} olmalı.", field=alan)
        return hata("invalid_argument", f"Geçersiz değer{f' ({alan})' if alan else ''}: {e.message}", field=alan)
    return None


class SahteAraclar:
    """Bellekte sahte arka uç: oluşturulanı saklar, listeleyince döner, silince kaldırır. Gerçek etki yok."""

    def __init__(self):
        self.kayitlar: dict[str, dict] = {}
        self._sayac = itertools.count(101)

    def __call__(self, ad: str, arg: dict) -> dict:
        eylem = ad.rsplit("_", 1)[-1]
        if eylem in ("create", "add", "set") or ad == "calendar_create_event":
            kimlik = f"{ad.split('_')[0][:2]}_{next(self._sayac)}"
            self.kayitlar[kimlik] = {"tur": ad.split("_")[0], **arg}
            return {"ok": True, "data": {"id": kimlik, **arg}}
        if eylem in ("list", "search") or "list" in ad:
            tur = ad.split("_")[0]
            return {"ok": True, "data": {"items": [{"id": k, **v} for k, v in self.kayitlar.items() if v["tur"] == tur]}}
        if eylem == "delete" or ad == "calendar_delete_event":
            kimlik = next((v for k, v in arg.items() if k.endswith("_id")), None)
            if kimlik not in self.kayitlar or self.kayitlar[kimlik]["tur"] != ad.split("_")[0]:
                return hata("not_found", "Bu kimlikle bir kayıt bulunamadı.")
            del self.kayitlar[kimlik]
            return {"ok": True, "data": {"deleted": kimlik}}
        return {"ok": True, "data": {"sonuc": "tamam", **arg}}


class Harness:
    def __init__(self, model, araclar: list[dict], uygula=None, onay=None, onayli=frozenset(), azami_hata=3,
                 azami_adim=8):
        """model(mesajlar, araclar) → asistan mesajı (OpenAI biçimi). onay(ad, arg) → bool (silmelerde)."""
        self.model, self.araclar = model, araclar
        self.semalar = {a["function"]["name"]: a for a in araclar}
        self.uygula = uygula or SahteAraclar()
        from harness.tools import ONAYLI
        self.onay, self.onayli = onay or (lambda ad, arg: False), set(onayli) | ONAYLI
        self.azami_hata, self.azami_adim = azami_hata, azami_adim
        self.iz: list[dict] = []  # ölçüm için: her adımda ne oldu

    def tur(self, mesajlar: list[dict]) -> list[dict]:
        """Bir kullanıcı turunu sonuna kadar yürütür; eklenen mesajları döner (mesajlar yerinde güncellenir)."""
        bas, hatalar = len(mesajlar), 0
        for _ in range(self.azami_adim):
            araclar = self.araclar if hatalar < self.azami_hata else []
            m = self.model(mesajlar, araclar)
            m = {"role": "assistant", "content": m.get("content") or "", "tool_calls": m.get("tool_calls") or None}
            mesajlar.append({k: v for k, v in m.items() if v is not None})
            if not m["tool_calls"] or not araclar:
                self.iz.append({"olay": "cevap", "hata_sayisi": hatalar})
                break
            for c in m["tool_calls"]:
                sonuc = dogrula(c, self.semalar)
                arg = c["function"].get("arguments", {})
                arg = json.loads(arg) if isinstance(arg, str) and sonuc is None else arg
                if sonuc is None:
                    ad = c["function"]["name"]
                    if ad in self.onayli and not self.onay(ad, arg):
                        sonuc = hata("user_declined", "Kullanıcı işlemi onaylamadı.")
                    else:
                        try:
                            sonuc = self.uygula(ad, arg)
                        except Exception:  # arka uç hatası modele hata olarak döner, döngüyü kırmaz
                            sonuc = hata("unavailable", "Servis şu anda yanıt vermiyor.")
                    self.iz.append({"olay": "cagri", "arac": ad, "ok": sonuc.get("ok", False)})
                else:
                    hatalar += 1
                    self.iz.append({"olay": "dogrulama_hatasi", "kod": sonuc["error"]["code"]})
                    if hatalar >= self.azami_hata:
                        sonuc["error"]["message"] += " Deneme sınırı doldu; kullanıcıya yapamadığını söyle."
                mesajlar.append({"role": "tool", "tool_call_id": c.get("id", "c"), "name": c["function"]["name"],
                                 "content": json.dumps(sonuc, ensure_ascii=False)})
        return mesajlar[bas:]


def openai_model(url: str, model: str = "yerel", sicaklik: float = 0.0):
    import httpx

    def cagir(mesajlar, araclar):
        govde = {"model": model, "messages": copy.deepcopy(mesajlar), "temperature": sicaklik, "max_tokens": 1024}
        if araclar:
            govde["tools"] = araclar
        r = httpx.post(url.rstrip("/") + "/chat/completions", json=govde, timeout=300)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]
    return cagir


def main():
    from datetime import datetime

    from harness.tools import ONAYLI, TOOLS
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="http://127.0.0.1:8082/v1")
    a = p.parse_args()
    sistem = ("Sen kullanıcının kişisel asistanısın. Türkçe konuş.\n"
              f"Şu an: {datetime.now():%d.%m.%Y %H:%M} (Europe/Istanbul, +03:00)\nCihaz: pc\nBelirsizlikte sor: evet")
    h = Harness(openai_model(a.url), list(TOOLS.values()), onayli=ONAYLI,
                onay=lambda ad, arg: input(f"  [onay] {ad} {arg} — onaylıyor musun? (e/h) ").strip().lower() == "e")
    mesajlar = [{"role": "system", "content": sistem}]
    while (u := input("sen> ").strip()) not in ("", "çık", "q"):
        mesajlar.append({"role": "user", "content": u})
        for m in h.tur(mesajlar):
            if m["role"] == "tool":
                print(f"  [araç sonucu] {m['content']}")
            elif m.get("tool_calls"):
                for c in m["tool_calls"]:
                    print(f"  [çağrı] {c['function']['name']}({c['function']['arguments']})")
            else:
                print(f"asistan> {m['content']}")


if __name__ == "__main__":
    main()
