"""MASSIVE üzerinde etiketsiz araç sıralama. Girdi yalnız kullanıcı metni ve araç kartları."""
import json
from pathlib import Path

MODEL = "intfloat/multilingual-e5-small"
REV = "614241f622f53c4eeff9890bdc4f31cfecc418b3"


def sirala(sorular, kartlar):
    import torch
    from transformers import AutoModel, AutoTokenizer
    torch.set_num_threads(4)
    tok = AutoTokenizer.from_pretrained(MODEL, revision=REV)
    model = AutoModel.from_pretrained(MODEL, revision=REV).eval()

    @torch.inference_mode()
    def kodla(metinler):
        parcalar = []
        for i in range(0, len(metinler), 32):
            g = tok(metinler[i:i+32], padding=True, truncation=True, max_length=512, return_tensors="pt")
            h = model(**g).last_hidden_state
            maske = g["attention_mask"].unsqueeze(-1)
            ort = (h * maske).sum(1) / maske.sum(1)
            parcalar.append(torch.nn.functional.normalize(ort, dim=1))
        return torch.cat(parcalar)

    adlar = sorted(kartlar)
    metin = ["passage: " + ad.replace("_", " ") + " " + kartlar[ad] for ad in adlar]
    skor = kodla(["query: " + s for s in sorular]) @ kodla(metin).T
    return [[adlar[i] for i in dizi] for dizi in skor.argsort(dim=1, descending=True, stable=True).tolist()]


def sec(ornekler, n=5, siralayici=sirala):
    def kartlar(o):
        return {a["function"]["name"]: a["function"]["description"] for a in o["araclar"]}

    araclar = kartlar(ornekler[0])
    if not 0 < n <= len(araclar) or any(kartlar(o) != araclar for o in ornekler):
        raise ValueError("Araç listesi tutarsız")
    sorular = [next(m["content"] for m in o["mesajlar"] if m["role"] == "user") for o in ornekler]
    tekil = list(dict.fromkeys(sorular))
    sonuc = dict(zip(tekil, siralayici(tekil, araclar), strict=True))
    for o, soru in zip(ornekler, sorular):
        sira = sonuc[soru]
        if len(sira) != len(araclar) or set(sira) != set(araclar):
            raise ValueError("Geçersiz araç sıralaması")
        secilen = set(sira[:n])
        # Aynı listenin etkisini diğer beşli deneyle karşılaştırabilmek için bağıl sırayı koru.
        liste = [a for a in o["araclar"] if a["function"]["name"] in secilen]
        yield o | {"araclar": liste, "siralama": sira}


if __name__ == "__main__":
    kok = Path("data/bulk")
    with (kok / "massive_tr.jsonl").open(encoding="utf8") as dosya:
        cikti = list(sec(list(map(json.loads, dosya))))
    with (kok / "massive_e5.jsonl").open("x", encoding="utf8") as f:
        for o in cikti:
            print(json.dumps(o, ensure_ascii=False), file=f)
    for k in (1, 3, 5, 10):
        print(k, sum(bool(set(o["siralama"][:k]) & set(o["massive_gt"])) for o in cikti), len(cikti))
