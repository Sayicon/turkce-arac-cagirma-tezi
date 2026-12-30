import json
import random
from pathlib import Path

from harness.disa_aktar import dpo, karar_sirasi, sft

VERI = [json.loads(x) for x in (Path(__file__).parent.parent / "runs" / "smoke3" / "final.jsonl").read_text(encoding="utf-8").splitlines()]


def test_sft_sistem_ve_sozluk_argumanlar():
    for o in VERI:
        s = sft(o)
        assert s["messages"][0]["role"] == "system" and s["tools"]
        for m in s["messages"]:
            for c in m.get("tool_calls") or []:
                assert isinstance(c["function"]["arguments"], dict)


def test_kontrol_blogu_karar_sirasinda():
    for o in VERI:
        s = sft(o, kontrol=True)
        bloklu = [i for i, m in enumerate(s["messages"]) if m.get("reasoning_content")]
        assert bloklu == [karar_sirasi(o)]
        if o["hucre"]["karar"] in ("sor", "devam"):
            assert not s["messages"][bloklu[0]].get("tool_calls")  # soru sırası


def test_dpo_devam_reddedilen_uydurma_cagri():
    ciftler = [x for x in (dpo(o, random.Random(0)) for o in VERI) if x and x["tur"] == "devam"]
    assert ciftler
    for c in ciftler:
        assert not c["chosen"][0].get("tool_calls") and c["rejected"][0]["tool_calls"]
