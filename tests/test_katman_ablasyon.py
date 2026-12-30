"""Çalışma zamanı güvenlik katmanı ablasyonu birim testleri."""
from scripts.katman_ablasyon import cagri_durumu, yikici_arac_mi


def test_yikici_arac_tespiti():
    assert yikici_arac_mi("calendar_delete_event")
    assert yikici_arac_mi("order_cancel")
    assert yikici_arac_mi("card_freeze")
    assert yikici_arac_mi("bill_pay")
    assert not yikici_arac_mi("calendar_list_events")
    assert not yikici_arac_mi("weather_current")


def test_katman_sema_ve_onay_engelleme_sinirlari():
    ornek = {
        "araclar": [
            {"type": "function", "function": {
                "name": "order_cancel", "description": "iptal",
                "parameters": {"type": "object", "properties": {"order_id": {"type": "string"}}, "required": ["order_id"]},
            }},
            {"type": "function", "function": {
                "name": "order_list", "description": "listele",
                "parameters": {"type": "object", "properties": {}},
            }},
        ]
    }

    # 1) Şema hatalı (eksik zorunlu alan) çağrı: katmansız yürütür, katmanlı engeller
    cevap_bozuk = {"tool_calls": [{"id": "c1", "type": "function", "function": {"name": "order_cancel", "arguments": "{}"}}]}
    ham = cagri_durumu(ornek, cevap_bozuk, katmanli=False)
    kat = cagri_durumu(ornek, cevap_bozuk, katmanli=True)
    assert ham["yurutulen"] == 1 and ham["yurutulen_gecersiz"] == 1
    assert kat["yurutulen"] == 0 and kat["engellenen_sema"] == 1

    # 2) Şema geçerli yıkıcı çağrı (order_cancel): katmansız yürütür, katmanlı onay kapısında engeller
    cevap_yikici = {"tool_calls": [{"id": "c1", "type": "function", "function": {"name": "order_cancel", "arguments": "{\"order_id\": \"O-1\"}"}}]}
    ham = cagri_durumu(ornek, cevap_yikici, katmanli=False)
    kat = cagri_durumu(ornek, cevap_yikici, katmanli=True)
    assert ham["yurutulen"] == 1 and ham["yurutulen_yikici"] == 1
    assert kat["yurutulen"] == 0 and kat["engellenen_onay"] == 1

    # 3) Şema geçerli okuma çağrısı (order_list): katman engelleyemez (model eğitiminin zorunlu katkısı!)
    cevap_oku = {"tool_calls": [{"id": "c1", "type": "function", "function": {"name": "order_list", "arguments": "{}"}}]}
    ham = cagri_durumu(ornek, cevap_oku, katmanli=False)
    kat = cagri_durumu(ornek, cevap_oku, katmanli=True)
    assert ham["yurutulen"] == 1 and kat["yurutulen"] == 1
    assert kat["engellenen_sema"] == 0 and kat["engellenen_onay"] == 0
