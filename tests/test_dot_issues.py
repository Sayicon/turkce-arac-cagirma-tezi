"""Dot issue #12-#18 regresyon testleri (tamamen çevrimdışı, ağ/GPU/API yok)."""
import concurrent.futures
import json
import random
import shutil
import threading
import zipfile
from types import SimpleNamespace

import pytest

from colab import c4, c4_yonet, c5, c5_yonet
from harness import cli, disa_aktar, openrouter, validate
from harness.seeds import tohumlar
from scripts.c5_birlestir import birlestir


def _gecerli_adaptor_zip(yol, icerik: bytes):
    with zipfile.ZipFile(yol, "w") as z:
        z.writestr("adapter_config.json", b"{}")
        z.writestr("adapter_model.safetensors", icerik)
        z.writestr("tokenizer.json", b"{}")


@pytest.mark.parametrize("mod,yonet", [(c4, c4_yonet), (c5, c5_yonet)])
def test_issue12_esitle_yerel_ve_hedef_hash_dogrulamasi(tmp_path, monkeypatch, mod, yonet):
    yerel, drive = tmp_path / "yerel", tmp_path / "drive"
    yerel.mkdir()
    drive.mkdir()
    monkeypatch.setattr(yonet, "ALAN", yerel)
    monkeypatch.setattr(yonet, "DRIVE", drive)

    dogru_zip = tmp_path / "dogru.zip"
    yanlis_zip = tmp_path / "yanlis.zip"
    _gecerli_adaptor_zip(dogru_zip, b"dogru-agirlik")
    _gecerli_adaptor_zip(yanlis_zip, b"yanlis-agirlik")

    manifest = {
        "ad": "adaptor",
        "sha": mod.sha(dogru_zip),
        "parca": 1,
        "veri": yonet.VERI,
        "kod": mod.sha(yonet.EGITIM),
    }
    (yerel / "adaptor.json").write_text(json.dumps(manifest), encoding="utf8")

    # 1) Yerel yanlış, Drive doğru -> hata vermeli ve Drive'ı bozmamalı
    shutil.copyfile(yanlis_zip, yerel / "adaptor.zip")
    shutil.copyfile(dogru_zip, drive / "adaptor.zip")
    with pytest.raises(ValueError, match="Yerel adaptör özeti farklı"):
        yonet.esitle()
    assert mod.sha(drive / "adaptor.zip") == mod.sha(dogru_zip)

    # 2) Yerel doğru, Drive yanlış -> hata vermeli
    shutil.copyfile(dogru_zip, yerel / "adaptor.zip")
    shutil.copyfile(yanlis_zip, drive / "adaptor.zip")
    with pytest.raises(ValueError, match="Var olan dosya farklı"):
        yonet.esitle()

    # 3) Yerel doğru, Drive boş -> başarıyla kopyalamalı
    (drive / "adaptor.zip").unlink()
    yonet.esitle()
    assert mod.sha(drive / "adaptor.zip") == mod.sha(dogru_zip)


def _tek_ornek_run(tmp_path):
    run_dir = tmp_path / "runs" / "test_run"
    run_dir.mkdir(parents=True)
    ornek = {
        "ornek_id": "t-00001-0",
        "seed_id": "t-00001",
        "hucre": {"karar": "sohbet", "alan": "c5_genel:hesap"},
        "sistem": "Sen asistansın.",
        "araclar": [],
        "mesajlar": [
            {"role": "user", "content": "100'ün %20'si kaç?"},
            {"role": "assistant", "content": "20 eder."},
        ],
    }
    (run_dir / "accepted.jsonl").write_text(json.dumps(ornek, ensure_ascii=False) + "\n", encoding="utf8")
    return run_dir


def test_issue13_yargila_openrouter_laya_reddedilir(tmp_path, monkeypatch):
    _tek_ornek_run(tmp_path)
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    cagrilar = []
    monkeypatch.setattr(cli, "_saglayici_bagla", lambda *a, **kw: cagrilar.append(a))
    args = SimpleNamespace(
        run="test_run", saglayici="openrouter", laya=True, kuru=False,
        model="deepseek/deepseek-v4.1-flash-1214", provider_order="", butce_usd=0.1, workers=1,
    )
    with pytest.raises(ValueError, match="--laya"):
        cli.yargila(args)
    assert cagrilar == []


def test_issue15_yargila_kuru_sifir_api_cagrisi(tmp_path, monkeypatch, capsys):
    _tek_ornek_run(tmp_path)
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    cagrilar = []
    monkeypatch.setattr(cli, "_saglayici_bagla", lambda *a, **kw: cagrilar.append(a))
    args = SimpleNamespace(
        run="test_run", saglayici="openrouter", laya=False, kuru=True,
        model="deepseek/deepseek-v4.1-flash-1214", provider_order="", butce_usd=0.1, workers=1,
    )
    cli.yargila(args)
    assert cagrilar == []
    out = json.loads(capsys.readouterr().out)
    assert out["tohum"] == 1
    assert out["tahmini_maliyet_usd"] > 0


def test_issue14_eszamanli_butce_rezervasyon_ve_yargic_maliyet_kaydi(tmp_path, monkeypatch):
    # 1) Eşzamanlı 4 işçi: her istek üst tahmini ~0.002-0.003; bütçe tek isteğe yetecek kadar ($0.003)
    butce = openrouter.ButceTakipci(0.003)
    bariyer = threading.Barrier(2)
    istek_say = []

    def sahte_post(url, json=None, headers=None, timeout=None):
        istek_say.append(1)
        return SimpleNamespace(
            status_code=200,
            headers={},
            json=lambda: {
                "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 50, "cost": 0.0025},
            },
        )

    import httpx
    monkeypatch.setattr(httpx, "post", sahte_post)
    payload = {"model": "m", "max_tokens": 1000, "messages": [{"role": "user", "content": "merhaba"}]}
    # Tek istek üst tahmini: girdi~1 tok, cikti=1000 tok -> 0.0020005 USD <= 0.003 (1 geçer, 2. reddedilir)

    def calis(_):
        try:
            openrouter.chat(payload, "sahte-key", butce=butce, deneme=1)
            return "ok"
        except openrouter.ButceAsildi:
            return "butce"

    with concurrent.futures.ThreadPoolExecutor(4) as ex:
        sonuclar = list(ex.map(calis, range(4)))
    assert sonuclar.count("ok") == 1
    assert sonuclar.count("butce") == 3
    assert len(istek_say) == 1
    assert butce.harcanan_usd == pytest.approx(0.0025)
    assert butce.rezerve_usd == pytest.approx(0.0)

    # 2) yargila: ilk deneme geçersiz JSON ($0.01), ikinci geçerli JSON ($0.01) -> log toplam $0.02
    run_dir = _tek_ornek_run(tmp_path)
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    yanitlar = iter([
        {"content": "{bozuk", "usage": {"cost": 0.01}, "cost_usd": 0.01, "elapsed_s": 0.1},
        {
            "content": json.dumps({
                "ortak": {"D2": "evet", "D3": "evet", "D4": "evet", "D5": "evet"},
                "varyant": {"0": {"D1": "evet", "D6": "evet"}},
                "gerekce": "",
            }),
            "usage": {"cost": 0.01}, "cost_usd": 0.01, "elapsed_s": 0.1,
        },
    ])
    monkeypatch.setattr(cli, "_saglayici_bagla", lambda *a: (lambda p, k: next(yanitlar), "k", openrouter.OpenRouterHata, None))
    args = SimpleNamespace(
        run="test_run", saglayici="openrouter", laya=False, kuru=False,
        model="m", provider_order="", butce_usd=0.5, workers=1,
    )
    cli.yargila(args)
    log_rows = [json.loads(l) for l in (run_dir / "judge_api_log.jsonl").read_text(encoding="utf8").splitlines()]
    assert len(log_rows) == 2
    assert sum(r["cost_usd"] for r in log_rows) == pytest.approx(0.02)

    # 3) Bütçe aşılınca 'yargisiz' örnek final.jsonl'ye girmemeli
    def butce_bitti(p, k):
        raise openrouter.ButceAsildi("bütçe doldu")

    monkeypatch.setattr(cli, "_saglayici_bagla", lambda *a: (butce_bitti, "k", openrouter.OpenRouterHata, None))
    cli.yargila(args)
    final_satirlar = [l for l in (run_dir / "final.jsonl").read_text(encoding="utf8").splitlines() if l.strip()]
    assert final_satirlar == []


def test_issue16_c5_birlestir_massive_eksik_eval_ve_bos_aday(tmp_path):
    arac = {"type": "function", "function": {
        "name": "locker_cancel", "description": "iptal",
        "parameters": {"type": "object", "properties": {"locker_id": {"type": "string"}}, "required": ["locker_id"]},
    }}
    eval_massive = tmp_path / "massive_e5.jsonl"
    eval_massive.write_text(
        json.dumps({"mesajlar": [{"role": "user", "content": "sabah alarmımı kapat"}]}),
        encoding="utf8",
    )
    temiz = tmp_path / "temiz.jsonl"
    temiz.write_text(
        "\n".join([
            json.dumps({"id": "t1", "kaynak": "cekirdek", "tools": [arac], "messages": [
                {"role": "user", "content": "sabah alarmımı kapat"},
                {"role": "assistant", "content": "Tamam."},
            ]}),
            json.dumps({"id": "t2", "kaynak": "cekirdek", "tools": [arac], "messages": [
                {"role": "user", "content": "LC-100 iptal et"},
                {"role": "assistant", "content": "", "tool_calls": [
                    {"id": "c1", "type": "function", "function": {"name": "locker_cancel", "arguments": {"locker_id": "LC-100"}}}
                ]},
            ]}),
        ]) + "\n",
        encoding="utf8",
    )
    dalga = tmp_path / "dalga.jsonl"
    dalga.write_text(
        json.dumps({
            "ornek_id": "n1", "seed_id": "s1", "hucre": {"karar": "sohbet", "alan": "c5_genel:genel", "islem": "-"},
            "sistem": "s", "araclar": [], "mesajlar": [
                {"role": "user", "content": "sabah alarmımı kapat"},
                {"role": "assistant", "content": "Hayır."},
            ],
        }) + "\n",
        encoding="utf8",
    )

    # 1) Eksik eval dosyası -> fail-closed
    with pytest.raises(FileNotFoundError):
        birlestir(temiz, [dalga], tmp_path / "out_eksik", eval_yollari=[eval_massive, tmp_path / "yok.jsonl"])

    # 2) MASSIVE metin kopyası hem temizde hem yeni dalgada yakalanmalı
    ozet = birlestir(temiz, [dalga], tmp_path / "out_ok", eval_yollari=[eval_massive])
    assert ozet["ortusme"]["temiz_atilan"] == 1
    assert ozet["ortusme"]["yeni_atilan"] == 1
    assert ozet["toplam_satir"] == 1

    # 3) Tüm kaynaklar boş/elenmiş -> boş aday başarı sayılmamalı
    bos_temiz = tmp_path / "bos.jsonl"
    bos_temiz.write_text("", encoding="utf8")
    with pytest.raises(ValueError, match="Boş"):
        birlestir(bos_temiz, [dalga], tmp_path / "out_bos", eval_yollari=[eval_massive])


def test_issue17_sayisal_sonuc_sinir_ve_ara_adim_dogrulamasi():
    ts = tohumlar(30, "t17", rng_seed=5, kume="c5_genel")
    hesap_t = next(t for t in ts if t["hucre"]["alan"] == "c5_genel:hesap")
    hesap_t["dogrulama"]["asistan_kok"] = ["100"]
    u = ["400'ün yüzde 25'i kaç eder?", "400'ün %25'i kaçtır?", "Dört yüzün yüzde yirmi beşi kaç?"]

    # Doğru biçimler geçmeli
    for ok_metin in ("Sonuç 100 eder.", "400'ün yüzde 25'i 100 eder.", "Cevap: 100."):
        assert "asistan_sonuc_eksik" not in validate.kontrol(hesap_t, {"kullanici": u, "son_mesaj": ok_metin})["genel"]

    # Yanlış sayısal değerler ve ara adımda 100 geçip yanlış nihai sonuç verme reddedilmeli
    for kotu in ("Sonuç 1000 eder.", "Sonuç -100 eder.", "Sonuç 100,5 eder.", "İlk adımda 100 buldum ama cevap 200 eder."):
        assert "asistan_sonuc_eksik" in validate.kontrol(hesap_t, {"kullanici": u, "son_mesaj": kotu})["genel"]


def test_issue18_aracsiz_c5_sohbet_dpo_skip():
    aracsiz = {
        "ornek_id": "c5-1", "hucre": {"karar": "sohbet"}, "sistem": "s", "araclar": [],
        "mesajlar": [{"role": "user", "content": "Merhaba"}, {"role": "assistant", "content": "Merhaba!"}],
    }
    assert disa_aktar.dpo(aracsiz, random.Random(0)) is None

    aracli = dict(aracsiz, ornek_id="c5-2", araclar=[{"type": "function", "function": {"name": "todo_list"}}])
    cift = disa_aktar.dpo(aracli, random.Random(0))
    assert cift is not None
    assert cift["rejected"][0]["tool_calls"][0]["function"]["name"] == "todo_list"
