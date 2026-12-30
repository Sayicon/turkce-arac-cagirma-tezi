"""Tur raporu ve elle kontrol örneklemi (specs/05)."""
import collections
import json
import random

from harness.seeds import KARAR_AGIRLIK


def kota_etkisi(usage: dict) -> int:
    """Kotaya yansıyan token: önbellekten okunan girdi %3 sayılır (EVREN, 30.09'da doğrulandı)."""
    girdi = usage.get("prompt_tokens", 0)
    onbellek = (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
    return round(girdi - onbellek + onbellek * 0.03 + usage.get("completion_tokens", 0))


def rapor(run: str, tohumlar: list, kabul: list, ret: list, cagrilar: list, sure_s: float) -> str:
    hucre = {t["seed_id"]: t["hucre"] for t in tohumlar}
    sayac = collections.defaultdict(lambda: collections.Counter())
    for o in kabul:
        sayac[o["hucre"]["karar"]]["kabul"] += 1
    for o in ret:
        sayac[hucre[o["seed_id"]]["karar"]]["ret"] += 1
    nedenler = collections.Counter(n.split(":")[0] for o in ret for n in o["ihlaller"])
    neden_karar = collections.defaultdict(collections.Counter)
    for o in ret:
        for n in o["ihlaller"]:
            neden_karar[n.split(":")[0]][hucre[o["seed_id"]]["karar"]] += 1

    toplam_w = sum(KARAR_AGIRLIK.values())
    hedef_toplam = len(kabul) + len(ret)
    satir = [f"# Tur raporu — {run}", "",
             f"Tohum: {len(tohumlar)} · örnek (3 varyant/tohum): {hedef_toplam} · kabul: {len(kabul)} "
             f"(%{100 * len(kabul) / max(1, hedef_toplam):.0f}) · süre: {sure_s / 60:.1f} dk", "",
             "## Karar bazında", "", "| Karar | Hedef pay | Kabul | Ret | Kabul oranı | Durum |", "|---|---|---|---|---|---|"]
    for karar, w in KARAR_AGIRLIK.items():
        c = sayac[karar]
        n = c["kabul"] + c["ret"]
        oran = c["kabul"] / n if n else 0
        hedef = w / toplam_w * len(kabul)
        durum = "zayıf" if n and oran < 0.6 else ("eksik" if c["kabul"] < 0.7 * hedef else "tamam")
        satir.append(f"| {karar} | %{100 * w / toplam_w:.0f} | {c['kabul']} | {c['ret']} | %{100 * oran:.0f} | {durum} |")
    satir += ["", "## Ret nedenleri", "", "| İhlal | Sayı | En çok görülen kararlar |", "|---|---|---|"]
    for n, s in nedenler.most_common():
        satir.append(f"| `{n}` | {s} | {', '.join(f'{k} ({v})' for k, v in neden_karar[n].most_common(3))} |")

    ok = [c for c in cagrilar if c.get("usage")]
    girdi = sum(c["usage"].get("prompt_tokens", 0) for c in ok)
    onbellek = sum((c["usage"].get("prompt_tokens_details") or {}).get("cached_tokens", 0) for c in ok)
    cikti = sum(c["usage"].get("completion_tokens", 0) for c in ok)
    kota = sum(kota_etkisi(c["usage"]) for c in ok)
    kalan = next((c["headers"].get("x-evren-daily-remaining-tokens") for c in reversed(ok) if c.get("headers")), "?")
    hata = [c for c in cagrilar if c.get("hata")]
    satir += ["", "## API", "",
              f"Çağrı: {len(cagrilar)} (hata: {len(hata)}) · girdi: {girdi:,} (önbellekten {onbellek:,}) · "
              f"çıktı: {cikti:,} · kotaya yansıyan: {kota:,} · tohum başı: {kota // max(1, len(ok)):,} · "
              f"kalan günlük kota: {kalan}",
              f"Ortalama çağrı süresi: {sum(c.get('elapsed_s', 0) for c in ok) / max(1, len(ok)):.1f} sn"]
    return "\n".join(satir) + "\n"


def _goster(o: dict) -> str:
    sat = [f"### {o['ornek_id']} · {o['hucre']['karar']} · {o['hucre']['alan']} · belirsizlik={o['hucre']['belirsizlik']} "
           f"· sor={'evet' if o['hucre']['ask_when_unsure'] else 'hayır'}", "", f"*{o['sistem'].splitlines()[1]}*", ""]
    if o.get("ihlaller"):
        sat += [f"**Ret:** {', '.join(o['ihlaller'])}", ""]
    for m in o["mesajlar"]:
        if m["role"] == "tool":
            sat.append(f"> 🔧 `{m['name']}` → `{m['content'][:220]}`")
        elif m.get("tool_calls"):
            for c in m["tool_calls"]:
                sat.append(f"> 🤖 **çağrı** `{c['function']['name']}({c['function']['arguments']})`")
        else:
            sat.append(f"> {'👤' if m['role'] == 'user' else '🤖'} {m['content']}")
        sat.append(">")
    return "\n".join(sat[:-1]) + "\n"


def ornekleme(kabul: list, ret: list, kac: int = 3, seed: int = 0) -> str:
    rng = random.Random(seed)
    sat = ["# Elle kontrol örneklemi", "",
           "Her karar için rastgele kabul edilenler ve birkaç ret. Kararını her örneğin altına not et.", ""]
    for karar in KARAR_AGIRLIK:
        k = [o for o in kabul if o["hucre"]["karar"] == karar]
        sat.append(f"## {karar} ({len(k)} kabul)\n")
        for o in rng.sample(k, min(kac, len(k))):
            sat.append(_goster(o))
    sat.append("## Ret örnekleri\n")
    for o in rng.sample(ret, min(8, len(ret))):
        sat.append(_goster(o))
    return "\n".join(sat)


def jsonl(yol, satirlar):
    with open(yol, "w", encoding="utf-8") as f:
        for s in satirlar:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")
