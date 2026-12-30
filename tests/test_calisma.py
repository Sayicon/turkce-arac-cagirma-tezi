import json

from harness.calisma import Harness, SahteAraclar, dogrula
from harness.tools import ONAYLI, TOOLS

SEMALAR = dict(TOOLS)


def test_takvim_silme_onay_ve_kayit():
    arka = SahteAraclar()
    kimlik = arka("calendar_create_event", {"title": "Ders"})["data"]["id"]
    assert not arka("todo_delete", {"todo_id": kimlik})["ok"]
    for onay in (None, lambda ad, arg: True):
        model = _senaryo({"tool_calls": [_c("calendar_delete_event", {"event_id": kimlik})]},
                          {"content": "Yanıt"})
        h = Harness(model, list(TOOLS.values()), uygula=arka, onay=onay)
        sonuc = json.loads(h.tur([])[1]["content"])
        if onay is None:
            assert sonuc["error"]["code"] == "user_declined"
            assert list(arka.kayitlar) == [kimlik]
        else:
            assert sonuc["data"]["deleted"] == kimlik and not arka.kayitlar


def _c(ad, arg):
    return {"id": "c1", "type": "function", "function": {"name": ad, "arguments": json.dumps(arg, ensure_ascii=False)}}


def _senaryo(*cevaplar):
    it = iter(cevaplar)
    return lambda mesajlar, araclar: next(it)


def test_dogrulama_kodlari():
    assert dogrula(_c("yok_boyle", {}), SEMALAR)["error"]["code"] == "unknown_tool"
    assert dogrula(_c("alarm_set", {}), SEMALAR)["error"]["code"] == "missing_argument"
    assert dogrula(_c("alarm_set", {"time": "07:00", "renk": "mavi"}), SEMALAR)["error"]["code"] == "unexpected_argument"
    gecersiz = {"id": "c1", "type": "function", "function": {"name": "alarm_set", "arguments": "{bozuk"}}
    assert dogrula(gecersiz, SEMALAR)["error"]["code"] == "invalid_json"


def test_hata_sonrasi_duzeltme():
    h = Harness(_senaryo({"tool_calls": [_c("todo_add", {"baslik": "süt al"})]},
                         {"tool_calls": [_c("todo_add", {"title": "Süt al"})]},
                         {"content": "Süt almayı listene ekledim."}), list(TOOLS.values()))
    yeni = h.tur([{"role": "system", "content": "s"}, {"role": "user", "content": "listeye süt al ekle"}])
    olaylar = [x["olay"] for x in h.iz]
    assert olaylar == ["dogrulama_hatasi", "cagri", "cevap"]
    assert json.loads(yeni[1]["content"])["error"]["code"] in ("missing_argument", "unexpected_argument")
    assert json.loads(yeni[3]["content"])["ok"] is True


def test_uc_hatada_araclar_kapanir():
    kotu = {"tool_calls": [_c("todo_add", {})]}
    gorulen = []

    def model(mesajlar, araclar):
        gorulen.append(len(araclar))
        return kotu if araclar else {"content": "Maalesef ekleyemedim."}
    h = Harness(model, list(TOOLS.values()))
    yeni = h.tur([{"role": "user", "content": "ekle"}])
    assert gorulen[:3] == [len(TOOLS)] * 3 and gorulen[3] == 0
    assert "Deneme sınırı" in yeni[-2]["content"] and yeni[-1]["content"] == "Maalesef ekleyemedim."


def test_silme_onayi_reddi_ve_sahte_arka_uc():
    s = SahteAraclar()
    kimlik = s("todo_add", {"title": "x"})["data"]["id"]
    h = Harness(_senaryo({"tool_calls": [_c("todo_delete", {"todo_id": kimlik})]}, {"content": "Silmedim."}),
                list(TOOLS.values()), uygula=s, onay=lambda ad, arg: False, onayli=ONAYLI)
    yeni = h.tur([{"role": "user", "content": "sil"}])
    assert json.loads(yeni[1]["content"])["error"]["code"] == "user_declined" and kimlik in s.kayitlar
