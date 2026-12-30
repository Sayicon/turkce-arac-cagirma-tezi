"""Dış veri olmadan da çeşitlilik ve düzeltme testlerini gerçek üreticiyle çalıştır."""
import json

import pytest


@pytest.fixture(scope="session", autouse=True)
def arac_havuzu(tmp_path_factory):
    from harness import c5_tohum, cesit

    if cesit.KAYNAK.exists():
        yield
        return

    yol = tmp_path_factory.mktemp("havuz") / "sentetik.jsonl"
    with yol.open("w", encoding="utf-8") as f:
        for i in range(64):
            ad = f"test{i}_alan{i // 4}"
            sema = {"type": "object", "required": ["sehir", "gun"], "properties": {
                "sehir": {"type": "string"}, "gun": {"type": "integer"},
                "birim": {"type": "string", "enum": ["km", "mil"]}}}
            arac = {"type": "function", "function": {"name": ad, "parameters": sema}}
            cagri = {"function": {"name": ad, "arguments": {"sehir": "İzmit", "gun": 12, "birim": "km"}}}
            ileti = {"role": "assistant", "tool_calls": [cagri]}
            print(json.dumps({"id": str(i), "messages": [ileti], "tools": [arac]}), file=f)

    with pytest.MonkeyPatch.context() as m:
        m.setattr(cesit, "KAYNAK", yol)
        cesit.havuz.cache_clear()
        cesit._hedef_gruplari.cache_clear()
        c5_tohum._temiz_kalabalik_havuz.cache_clear()
        try:
            yield
        finally:
            cesit.havuz.cache_clear()
            cesit._hedef_gruplari.cache_clear()
            c5_tohum._temiz_kalabalik_havuz.cache_clear()
