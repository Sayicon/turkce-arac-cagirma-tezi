"""Araç seti ve şemaları, alt küme seçimi (specs/02).

Şemaların tek kaynağı specs/02-arac-seti.md'deki JSON bloklarıdır; burada okunur.
"""
import copy
import json
import random
import re
from pathlib import Path

SPEC = Path(__file__).resolve().parent.parent / "specs" / "02-arac-seti.md"


def _yukle(md: str) -> dict[str, dict]:
    araclar = {}
    for blok in re.findall(r"```json\n(.*?)```", md, re.S):
        if '"type": "function"' in blok:
            t = json.loads(blok)
            araclar[t["function"]["name"]] = t
    return araclar


# specs/02 §7'nin altı değerlendirmeye ayrılmış araçlar: eğitim tohumlarına hiçbir biçimde girmez
_egitim_md, _, _heldout_md = SPEC.read_text(encoding="utf-8").partition("## 7. Değerlendirmeye ayrılmış araçlar")
TOOLS = _yukle(_egitim_md)
HELDOUT = _yukle(_heldout_md)
assert HELDOUT and not set(HELDOUT) & set(TOOLS)

ALAN = {
    "calendar_create_event": "takvim", "calendar_list_events": "takvim", "calendar_find_free_time": "takvim",
    "calendar_update_event": "takvim", "calendar_delete_event": "takvim",
    "todo_add": "yapilacak", "todo_list": "yapilacak", "todo_update": "yapilacak", "todo_delete": "yapilacak",
    "reminder_create": "hatirlatici", "reminder_list": "hatirlatici", "reminder_delete": "hatirlatici",
    "alarm_set": "alarm", "alarm_delete": "alarm",
    "contacts_search": "kisi", "memory_search": "hafiza", "file_search": "dosya",
}
ONAYLI = {n for n in TOOLS if "delete" in n.split("_")}  # [!] harness onay ister
YALNIZ_PC = {"file_search"}

assert set(ALAN) == set(TOOLS), "specs/02 ile ALAN tablosu uyuşmuyor"


def sema(ad: str, terfi: list[str] | None = None) -> dict:
    """Aracın şeması; E2 için `terfi` edilen opsiyonel alanlar zorunlu yapılır."""
    t = copy.deepcopy(TOOLS.get(ad) or HELDOUT[ad])
    for alan in terfi or []:
        p = t["function"]["parameters"]
        assert alan in p["properties"], (ad, alan)
        if alan not in p["required"]:
            p["required"].append(alan)
    return t


def alt_kume(hedefler: list[str], cihaz: str, rng: random.Random, celdirici: tuple[int, int] = (2, 5)) -> list[str]:
    """Hedef araçlar + çeldiriciler; en az bir çeldirici hedefle aynı alandan (varsa)."""
    havuz = [n for n in TOOLS if n not in hedefler and (cihaz == "pc" or n not in YALNIZ_PC)]
    secim = list(hedefler)
    ayni_alan = [n for n in havuz if any(ALAN[n] == ALAN.get(h) for h in hedefler)]
    if ayni_alan:
        secim.append(rng.choice(ayni_alan))
    kalan = [n for n in havuz if n not in secim]
    secim += rng.sample(kalan, k=min(len(kalan), rng.randint(*celdirici)))
    rng.shuffle(secim)
    return secim
