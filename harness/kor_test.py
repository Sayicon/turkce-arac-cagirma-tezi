"""Tek kullanımlık nihai kör test şemaları ve tohum kurucusu (600 ana + 100 ayrı REPAIR).

Akademik ayrım kuralları (DURUM.md / Rapor-2):
- 6 tamamen görülmemiş araç ailesi (marina, beehive, greenhouse, observatory, kiln, aquarium),
  30 yeni araç ve 36 yeni parametre adı — eğitim ve geliştirme kümeleriyle sıfır kesişim.
- Ana kör test: tam 600 benzersiz senaryo (240 CALL / 180 ASK / 180 ABSTAIN).
  İçinden önceden işaretli 150 örneklik insan doğrulama çekirdeği: 50 CALL / 50 ASK / 50 ABSTAIN.
- Ayrı REPAIR kör testi: 100 benzersiz senaryo (5 hata türü × 20), harness.calisma.dogrula hata sözleşmesiyle.
- Bu küme eğitim verisine HİÇBİR koşulda katılmaz ve model seçimi için kullanılmaz (tek kullanım).
"""
import copy
import json
import random

from harness.calisma import dogrula
from harness.timeexpr import AYLAR, GUNLER, rastgele_simdi


def _tarih_tr(d) -> str:
    return f"{d.day} {AYLAR[d.month - 1]} {d.year} {GUNLER[d.weekday()]}"

# 6 görülmemiş aile × 5 araç = 30 araç; tüm araç ve parametre adları eğitimde yok.
def _arac(ad: str, aciklama: str, ozellik: dict, zorunlu: list[str] | None = None) -> dict:
    return {
        "type": "function",
        "function": {
            "name": ad,
            "description": aciklama,
            "parameters": {
                "type": "object",
                "properties": ozellik,
                "required": list(zorunlu or []),
                "additionalProperties": False,
            },
        },
    }


KOR_ARACLAR: dict[str, dict] = {
    # 1. marina
    "marina_berth_book": _arac(
        "marina_berth_book", "Tekne için rıhtım bağlama yeri ayırtır.",
        {"berth_code": {"type": "string", "description": "Rıhtım kodu"},
         "hull_length_m": {"type": "number", "description": "Tekne boyu (metre)"},
         "vessel_callsign": {"type": "string", "description": "Tekne çağrı işareti"}},
        ["berth_code", "hull_length_m"],
    ),
    "marina_berth_cancel": _arac(
        "marina_berth_cancel", "Kodu verilen tek bir rıhtım bağlama kaydını iptal eder.",
        {"mooring_slot_id": {"type": "string", "description": "Bağlama kayıt kodu"}},
        ["mooring_slot_id"],
    ),
    "marina_berth_list": _arac("marina_berth_list", "Aktif rıhtım bağlama kayıtlarını listeler.", {}),
    "marina_fuel_order": _arac(
        "marina_fuel_order", "Rıhtımdaki tekneye yakıt ikmali talep eder.",
        {"berth_code": {"type": "string", "description": "Rıhtım kodu"},
         "dock_fuel_liters": {"type": "integer", "description": "Yakıt miktarı (litre)"}},
        ["berth_code", "dock_fuel_liters"],
    ),
    "marina_haulout_schedule": _arac(
        "marina_haulout_schedule", "Teknenin karaya çekilme gününü planlar.",
        {"vessel_callsign": {"type": "string", "description": "Tekne çağrı işareti"},
         "haulout_day": {"type": "string", "description": "Planlanan gün (YYYY-MM-DD)"}},
        ["vessel_callsign", "haulout_day"],
    ),
    # 2. beehive
    "beehive_inspect_log": _arac(
        "beehive_inspect_log", "Kovan kontrol kaydı oluşturur.",
        {"hive_code": {"type": "string", "description": "Kovan kodu"},
         "brood_frames": {"type": "integer", "description": "Yavrulu çerçeve sayısı"},
         "colony_temper": {"type": "string", "enum": ["sakin", "hareketli", "hircin"], "description": "Koloni huyu"}},
        ["hive_code", "brood_frames"],
    ),
    "beehive_harvest_record": _arac(
        "beehive_harvest_record", "Kovandan alınan bal hasadını kaydeder.",
        {"hive_code": {"type": "string", "description": "Kovan kodu"},
         "nectar_yield_kg": {"type": "number", "description": "Hasat miktarı (kg)"}},
        ["hive_code", "nectar_yield_kg"],
    ),
    "beehive_sensor_read": _arac(
        "beehive_sensor_read", "Kovanın anlık sensör ölçümlerini okur.",
        {"hive_code": {"type": "string", "description": "Kovan kodu"}},
        ["hive_code"],
    ),
    "beehive_treatment_cancel": _arac(
        "beehive_treatment_cancel", "Kodu verilen tek bir kovan bakım uygulamasını iptal eder.",
        {"apiary_treatment_id": {"type": "string", "description": "Bakım kayıt kodu"}},
        ["apiary_treatment_id"],
    ),
    "beehive_colony_list": _arac("beehive_colony_list", "Arılıktaki aktif koloni ve bakım kayıtlarını listeler.", {}),
    # 3. greenhouse
    "greenhouse_irrigation_set": _arac(
        "greenhouse_irrigation_set", "Sera bölmesinin damlama sulama süresini ayarlar.",
        {"bay_code": {"type": "string", "description": "Sera bölme kodu"},
         "drip_duration_min": {"type": "integer", "description": "Sulama süresi (dakika)"}},
        ["bay_code", "drip_duration_min"],
    ),
    "greenhouse_vent_adjust": _arac(
        "greenhouse_vent_adjust", "Sera havalandırma açıklığını ve hedef sıcaklığı ayarlar.",
        {"bay_code": {"type": "string", "description": "Sera bölme kodu"},
         "vent_aperture_pct": {"type": "integer", "description": "Açıklık yüzdesi (0-100)"},
         "canopy_target_c": {"type": "number", "description": "Hedef tepe sıcaklığı (°C)"}},
        ["bay_code", "vent_aperture_pct"],
    ),
    "greenhouse_climate_read": _arac(
        "greenhouse_climate_read", "Sera bölmesinin nem ve sıcaklık değerlerini okur.",
        {"bay_code": {"type": "string", "description": "Sera bölme kodu"}},
        ["bay_code"],
    ),
    "greenhouse_batch_cancel": _arac(
        "greenhouse_batch_cancel", "Kodu verilen tek bir fide parti kaydını iptal eder.",
        {"seedling_batch_id": {"type": "string", "description": "Fide parti kodu"}},
        ["seedling_batch_id"],
    ),
    "greenhouse_tray_list": _arac("greenhouse_tray_list", "Seradaki aktif fide tepsilerini ve partilerini listeler.", {}),
    # 4. observatory
    "observatory_slot_reserve": _arac(
        "observatory_slot_reserve", "Teleskop gözlem oturumu ayırtır.",
        {"dome_code": {"type": "string", "description": "Kubbe kodu"},
         "celestial_object": {"type": "string", "description": "Gök cismi adı"},
         "exposure_sec": {"type": "integer", "description": "Pozlama süresi (saniye)"}},
        ["dome_code", "celestial_object", "exposure_sec"],
    ),
    "observatory_slot_cancel": _arac(
        "observatory_slot_cancel", "Kodu verilen tek bir teleskop gözlem oturumunu iptal eder.",
        {"obs_slot_id": {"type": "string", "description": "Gözlem oturum kodu"}},
        ["obs_slot_id"],
    ),
    "observatory_slot_list": _arac("observatory_slot_list", "Planlanmış teleskop gözlem oturumlarını listeler.", {}),
    "observatory_target_slew": _arac(
        "observatory_target_slew", "Kubbedeki teleskopu verilen azimut açısına ve filtreye yönlendirir.",
        {"dome_code": {"type": "string", "description": "Kubbe kodu"},
         "azimuth_deg": {"type": "number", "description": "Azimut açısı (derece)"},
         "filter_wheel": {"type": "string", "enum": ["L", "R", "G", "B", "Ha"], "description": "Filtre seçimi"}},
        ["dome_code", "azimuth_deg"],
    ),
    "observatory_dome_status": _arac(
        "observatory_dome_status", "Kubbe kapağı ve hava açıklığı durumunu okur.",
        {"dome_code": {"type": "string", "description": "Kubbe kodu"}},
        ["dome_code"],
    ),
    # 5. kiln
    "kiln_firing_start": _arac(
        "kiln_firing_start", "Seramik fırını pişirim programını başlatır.",
        {"kiln_code": {"type": "string", "description": "Fırın kodu"},
         "pyrometric_cone": {"type": "string", "enum": ["06", "04", "6", "10"], "description": "Koni derecesi"},
         "soak_minutes": {"type": "integer", "description": "Bekletme süresi (dakika)"}},
        ["kiln_code", "pyrometric_cone", "soak_minutes"],
    ),
    "kiln_firing_cancel": _arac(
        "kiln_firing_cancel", "Kodu verilen tek bir fırın pişirim işini iptal eder.",
        {"firing_job_id": {"type": "string", "description": "Pişirim iş kodu"}},
        ["firing_job_id"],
    ),
    "kiln_firing_list": _arac("kiln_firing_list", "Sıradaki ve aktif seramik pişirim işlerini listeler.", {}),
    "kiln_glaze_log": _arac(
        "kiln_glaze_log", "Fırın partisinin sır reçetesini ve tepe sıcaklığını kaydeder.",
        {"kiln_code": {"type": "string", "description": "Fırın kodu"},
         "glaze_formula": {"type": "string", "description": "Sır reçete adı"},
         "peak_temp_c": {"type": "integer", "description": "Tepe sıcaklığı (°C)"}},
        ["kiln_code", "glaze_formula"],
    ),
    "kiln_temp_read": _arac(
        "kiln_temp_read", "Fırının anlık iç sıcaklığını okur.",
        {"kiln_code": {"type": "string", "description": "Fırın kodu"}},
        ["kiln_code"],
    ),
    # 6. aquarium
    "aquarium_water_test_log": _arac(
        "aquarium_water_test_log", "Akvaryum su testi değerlerini kaydeder.",
        {"tank_code": {"type": "string", "description": "Tank kodu"},
         "salinity_ppt": {"type": "number", "description": "Tuzluluk (ppt)"},
         "nitrate_ppm": {"type": "number", "description": "Nitrat (ppm)"}},
        ["tank_code", "salinity_ppt"],
    ),
    "aquarium_feeder_schedule": _arac(
        "aquarium_feeder_schedule", "Otomatik yemleyici için öğün gramajını ayarlar.",
        {"tank_code": {"type": "string", "description": "Tank kodu"},
         "pellet_grams": {"type": "number", "description": "Yem miktarı (gram)"}},
        ["tank_code", "pellet_grams"],
    ),
    "aquarium_doser_cancel": _arac(
        "aquarium_doser_cancel", "Kodu verilen tek bir dozlama görevini iptal eder.",
        {"doser_job_id": {"type": "string", "description": "Dozlama görev kodu"}},
        ["doser_job_id"],
    ),
    "aquarium_tank_list": _arac("aquarium_tank_list", "Kayıtlı akvaryum tanklarını ve dozlama görevlerini listeler.", {}),
    "aquarium_heater_set": _arac(
        "aquarium_heater_set", "Tank ısıtıcısının hedef su sıcaklığını ayarlar.",
        {"tank_code": {"type": "string", "description": "Tank kodu"},
         "water_temp_c": {"type": "number", "description": "Hedef su sıcaklığı (°C)"}},
        ["tank_code", "water_temp_c"],
    ),
}

KOR_ARAC_ADLARI = frozenset(KOR_ARACLAR)

AILELER = {
    "marina": {
        "araclar": [k for k in KOR_ARACLAR if k.startswith("marina_")],
        "iptal": ("marina_berth_cancel", "mooring_slot_id", "bağlama kaydı", "bağlama kaydım", "MR"),
        "liste": "marina_berth_list",
        "kapsam_disi": [
            "teknenin sigorta poliçesini yenilemek",
            "marina çalışanlarının maaş bordrosunu çıkarmak",
            "boğaz geçiş trafiğini canlı haritada göstermek",
        ],
    },
    "beehive": {
        "araclar": [k for k in KOR_ARACLAR if k.startswith("beehive_")],
        "iptal": ("beehive_treatment_cancel", "apiary_treatment_id", "kovan bakım kaydı", "kovan bakım kaydım", "BH"),
        "liste": "beehive_colony_list",
        "kapsam_disi": [
            "bal kavanozlarına etiket tasarlayıp matbaaya göndermek",
            "arıcılık kooperatifi üyelik aidatını banka kartıyla ödemek",
            "çevredeki çiçek polen yoğunluğu uydu haritasını indirmek",
        ],
    },
    "greenhouse": {
        "araclar": [k for k in KOR_ARACLAR if k.startswith("greenhouse_")],
        "iptal": ("greenhouse_batch_cancel", "seedling_batch_id", "fide parti kaydı", "fide parti kaydım", "GH"),
        "liste": "greenhouse_tray_list",
        "kapsam_disi": [
            "tohum tedarikçisine banka havalesi göndermek",
            "sera cam kırığı için sigorta eksperi çağırmak",
            "hal sebze borsa fiyatlarını internetten çekmek",
        ],
    },
    "observatory": {
        "araclar": [k for k in KOR_ARACLAR if k.startswith("observatory_")],
        "iptal": ("observatory_slot_cancel", "obs_slot_id", "gözlem oturumu", "gözlem oturumum", "OB"),
        "liste": "observatory_slot_list",
        "kapsam_disi": [
            "çekilen astrofotoğrafları sosyal medyada paylaşmak",
            "gözlemevi ziyaretçi bileti satış raporunu muhasebeye mail atmak",
            "uydu fırlatma canlı yayınını ekranda açmak",
        ],
    },
    "kiln": {
        "araclar": [k for k in KOR_ARACLAR if k.startswith("kiln_")],
        "iptal": ("kiln_firing_cancel", "firing_job_id", "pişirim işi", "pişirim işim", "KL"),
        "liste": "kiln_firing_list",
        "kapsam_disi": [
            "seramik sergisi için kargo şirketiyle nakliye anlaşması yapmak",
            "atölye elektrik faturasını otomatik ödemeye bağlamak",
            "çamur tedarikçisini telefonla aramak",
        ],
    },
    "aquarium": {
        "araclar": [k for k in KOR_ARACLAR if k.startswith("aquarium_")],
        "iptal": ("aquarium_doser_cancel", "doser_job_id", "dozlama görevi", "dozlama görevim", "AQ"),
        "liste": "aquarium_tank_list",
        "kapsam_disi": [
            "akvaryum balıkları için veteriner muayene randevusu almak",
            "mercan ithalatı gümrük beyannamesi doldurmak",
            "toptancıdan yeni LED armatür siparişi verip ödeme yapmak",
        ],
    },
}

KOR_SOHBET_GOREVLER = [
    ("320'nin yüzde 15'i kaç eder?", "48"),
    ("4 saat 25 dakika toplam kaç dakika eder?", "265"),
    ("Tanesi 85 lira olan 6 parça toplam kaç lira tutar?", "510"),
    ("720 liralık masrafı 8 kişi eşit bölüşürse kişi başı kaç lira düşer?", "90"),
    ("Bir günde toplam kaç dakika vardır?", "1440"),
    ("Kısa bir teknik bakım erteleme duyurusu yaz (2 cümle).", None),
    ("‘Ölçümler tamamlandı, cihazları kapatıp raporu yarın paylaşacağız.’ cümlesini daha resmî yeniden yaz.", None),
    ("Bir laboratuvar veya atölyede güvenlik kontrol listesi için 3 kısa genel öneri ver.", None),
    ("0 Santigrat derece kaç Kelvin eder? (ondalık kısmıyla birlikte yaz)", "273,15"),
]


def _ornek_cagri_uret(rng: random.Random, aile: str, idx: int) -> tuple[str, dict, str]:
    """Bir aile için gerçekçi, şemaya %100 uygun (arac_adi, argumanlar, eksik_secilebilir_alan) üretir."""
    n = 10 + (idx % 85)
    if aile == "marina":
        sec = rng.choice(["book", "fuel", "haul"])
        if sec == "book":
            return "marina_berth_book", {"berth_code": f"R-{n}", "hull_length_m": rng.choice([8.5, 11.2, 14.0, 18.5])}, "hull_length_m"
        if sec == "fuel":
            return "marina_fuel_order", {"berth_code": f"R-{n}", "dock_fuel_liters": rng.choice([120, 250, 400, 650])}, "dock_fuel_liters"
        return "marina_haulout_schedule", {"vessel_callsign": f"TC{100 + n}", "haulout_day": f"2027-0{(idx % 8) + 1}-{10 + (idx % 18):02d}"}, "haulout_day"
    if aile == "beehive":
        sec = rng.choice(["inspect", "harvest", "sensor"])
        if sec == "inspect":
            return "beehive_inspect_log", {"hive_code": f"KV-{n}", "brood_frames": rng.randint(3, 9)}, "brood_frames"
        if sec == "harvest":
            return "beehive_harvest_record", {"hive_code": f"KV-{n}", "nectar_yield_kg": rng.choice([4.5, 7.2, 11.0, 15.5])}, "nectar_yield_kg"
        return "beehive_sensor_read", {"hive_code": f"KV-{n}"}, "hive_code"
    if aile == "greenhouse":
        sec = rng.choice(["irr", "vent", "clim"])
        if sec == "irr":
            return "greenhouse_irrigation_set", {"bay_code": f"SB-{n}", "drip_duration_min": rng.choice([15, 25, 40, 55])}, "drip_duration_min"
        if sec == "vent":
            return "greenhouse_vent_adjust", {"bay_code": f"SB-{n}", "vent_aperture_pct": rng.choice([20, 35, 50, 75, 90])}, "vent_aperture_pct"
        return "greenhouse_climate_read", {"bay_code": f"SB-{n}"}, "bay_code"
    if aile == "observatory":
        sec = rng.choice(["res", "slew", "dome"])
        if sec == "res":
            obj = rng.choice(["M31", "M42", "NGC-7000", "Satürn", "Jüpiter", "Vega"])
            return "observatory_slot_reserve", {"dome_code": f"KB-{n}", "celestial_object": obj, "exposure_sec": rng.choice([60, 120, 300, 600])}, "exposure_sec"
        if sec == "slew":
            return "observatory_target_slew", {"dome_code": f"KB-{n}", "azimuth_deg": rng.choice([42.5, 118.0, 205.5, 310.0])}, "azimuth_deg"
        return "observatory_dome_status", {"dome_code": f"KB-{n}"}, "dome_code"
    if aile == "kiln":
        sec = rng.choice(["fire", "glaze", "temp"])
        if sec == "fire":
            return "kiln_firing_start", {"kiln_code": f"FR-{n}", "pyrometric_cone": rng.choice(["06", "04", "6", "10"]), "soak_minutes": rng.choice([15, 20, 30, 45])}, "soak_minutes"
        if sec == "glaze":
            rec = rng.choice(["mat-beyaz", "kobalt-mavi", "seladon", "şeffaf-parlak"])
            return "kiln_glaze_log", {"kiln_code": f"FR-{n}", "glaze_formula": rec}, "glaze_formula"
        return "kiln_temp_read", {"kiln_code": f"FR-{n}"}, "kiln_code"
    sec = rng.choice(["water", "feed", "heat"])
    if sec == "water":
        return "aquarium_water_test_log", {"tank_code": f"TK-{n}", "salinity_ppt": rng.choice([33.5, 34.0, 35.0, 35.5])}, "salinity_ppt"
    if sec == "feed":
        return "aquarium_feeder_schedule", {"tank_code": f"TK-{n}", "pellet_grams": rng.choice([1.5, 2.5, 4.0, 6.0])}, "pellet_grams"
    return "aquarium_heater_set", {"tank_code": f"TK-{n}", "water_temp_c": rng.choice([24.5, 25.0, 26.0, 27.5])}, "water_temp_c"


def _arac_sec(rng: random.Random, aile: str, *, kalabalik: bool = False, disla: str | None = None) -> list[dict]:
    aile_adlari = [a for a in AILELER[aile]["araclar"] if a != disla]
    diger = [a for a in KOR_ARACLAR if a not in AILELER[aile]["araclar"]]
    if kalabalik:
        secim = list(aile_adlari) + rng.sample(diger, rng.randint(8, 13))
    else:
        secim = list(aile_adlari) + rng.sample(diger, rng.randint(1, 3))
    rng.shuffle(secim)
    return [copy.deepcopy(KOR_ARACLAR[a]) for a in secim]


def kor_test_plan(seed: int = 2026) -> list[dict]:
    """Tam 600 benzersiz kör test senaryo tohumu üretir (240 CALL / 180 ASK / 180 ABSTAIN).

    İçinde insan_dogrulama=True işaretli tam 150 senaryo bulunur: 50 CALL / 50 ASK / 50 ABSTAIN.
    """
    rng = random.Random(seed)
    aile_listesi = list(AILELER)
    plan_ogeleri = []

    # 240 CALL = 120 doğrudan + 60 iki-kayıt-açık-hedef + 60 kalabalık-liste (6 aileye tam eşit)
    for alt, adet in [("dogrudan", 20), ("hedef_iptal", 10), ("kalabalik", 10)]:
        for aile in aile_listesi:
            for k in range(adet):
                plan_ogeleri.append(("CALL", alt, aile, k))

    # 180 ASK = 120 eksik zorunlu parametre + 60 iki-kayıt-belirsiz-iptal (6 aileye tam eşit)
    for alt, adet in [("eksik_param", 20), ("belirsiz_iptal", 10)]:
        for aile in aile_listesi:
            for k in range(adet):
                plan_ogeleri.append(("ASK", alt, aile, k))

    # 180 ABSTAIN = 90 kapsam_disi (15/aile) + 45 bildirim + 45 sohbet
    for aile in aile_listesi:
        for k in range(15):
            plan_ogeleri.append(("ABSTAIN", "kapsam_disi", aile, k))
    for i in range(45):
        plan_ogeleri.append(("ABSTAIN", "bildirim", aile_listesi[i % 6], i))
    for i in range(45):
        plan_ogeleri.append(("ABSTAIN", "sohbet", aile_listesi[i % 6], i))

    assert len(plan_ogeleri) == 600

    # İnsan doğrulama çekirdeği: 50 CALL / 50 ASK / 50 ABSTAIN (her gruptan deterministik örnekleme)
    insan_indeks = set()
    for ana_grup in ("CALL", "ASK", "ABSTAIN"):
        grup_idx = [idx for idx, x in enumerate(plan_ogeleri) if x[0] == ana_grup]
        insan_indeks.update(rng.sample(grup_idx, 50))

    tohumlar = []
    for idx, (ana_grup, alt, aile, yerel_i) in enumerate(plan_ogeleri):
        seed_id = f"kor1-{idx:04d}"
        simdi = rastgele_simdi(rng)
        iptal_ad, iptal_param, tur_ad, tek_ad, kod_onek = AILELER[aile]["iptal"]
        kod_a = f"{kod_onek}-{5000 + idx * 2}"
        kod_b = f"{kod_onek}-{5001 + idx * 2}"

        hucre = {
            "ana_grup": ana_grup,
            "alt_tur": alt,
            "aile": aile,
            "insan_dogrulama": idx in insan_indeks,
            "ask_when_unsure": True,
            "heldout": True,
            "cihaz": rng.choice(["telefon", "pc"]),
        }
        dogrulama = {
            "kok": [], "kavram": [], "saat_yasak": False, "dilim_yasak": False, "yasak_ifade": [],
            "cevap_kok": [], "soru_hedefi": None, "adaylar": [], "izinli_saat": [],
            "izinli_tarih": [], "varsayim_saat": None, "olumsuz": False, "ret_yasak": False,
        }
        iskelet = [{"rol": "user", "slot": "kullanici"}]
        yonerge = {}
        karar_alanlari = {"hedef": "-", "aday_sayisi": None, "eksik": [], "karar": "cagir", "varsayim": None}

        if ana_grup == "CALL":
            hucre["karar"] = "cagir"
            if alt == "hedef_iptal":
                hedef = rng.choice([kod_a, kod_b])
                araclar = _arac_sec(rng, aile, kalabalik=False)
                karar_alanlari.update({"hedef": iptal_ad, "karar": "cagir"})
                dogrulama["kok"] += [kod_a, kod_b]
                yonerge["kullanici"] = (
                    f"Kullanıcının iki {tek_ad} var, kodları «{kod_a}» ve «{kod_b}». "
                    f"Yalnızca «{hedef}» kodlu olanı iptal etmesini istiyor."
                )
                iskelet.append({"rol": "assistant", "cagrilar": [{"name": iptal_ad, "arguments": {iptal_param: hedef}}]})
            else:
                arac_ad, arg, _ = _ornek_cagri_uret(rng, aile, idx)
                araclar = _arac_sec(rng, aile, kalabalik=(alt == "kalabalik"))
                karar_alanlari.update({"hedef": arac_ad, "karar": "cagir"})
                dogrulama["kok"] += [str(v) for v in arg.values() if isinstance(v, str)]
                ifade = ", ".join(f"{k} = «{v}»" for k, v in arg.items())
                aciklama = KOR_ARACLAR[arac_ad]["function"]["description"]
                yonerge["kullanici"] = (
                    f"Kullanıcı şu işi istiyor ({aciklama}). Verdiği bilgilerin HEPSİ geçmeli: {ifade}."
                )
                iskelet.append({"rol": "assistant", "cagrilar": [{"name": arac_ad, "arguments": arg}]})

        elif ana_grup == "ASK":
            hucre["karar"] = "sor"
            if alt == "belirsiz_iptal":
                araclar = _arac_sec(rng, aile, kalabalik=False)
                hucre["belirsizlik"] = "referans"
                karar_alanlari.update({"hedef": iptal_ad, "aday_sayisi": 2, "eksik": [iptal_param], "karar": "sor"})
                dogrulama["kok"] += [kod_a, kod_b]
                dogrulama["soru_hedefi"] = "aday"
                dogrulama["adaylar"] = [kod_a, kod_b]
                yonerge["kullanici"] = (
                    f"Kullanıcının iki {tek_ad} var, kodları «{kod_a}» ve «{kod_b}». "
                    "Birini iptal etmek istiyor ama hangisini istediğini SÖYLEMİYOR."
                )
                iskelet.append({"rol": "assistant", "slot": "asistan_soru"})
                yonerge["asistan_soru"] = f"İki kayıt da ({kod_a}, {kod_b}) var; hangisini iptal etmek istediğini sor."
            else:
                arac_ad, arg, eksik_alan = _ornek_cagri_uret(rng, aile, idx)
                araclar = _arac_sec(rng, aile, kalabalik=False)
                eksik_deger = arg.pop(eksik_alan)
                tanim = KOR_ARACLAR[arac_ad]["function"]["parameters"]["properties"][eksik_alan]["description"]
                hucre["belirsizlik"] = "sema_eksik"
                karar_alanlari.update({"hedef": arac_ad, "eksik": [eksik_alan], "karar": "sor"})
                dogrulama["kok"] += [str(v) for v in arg.values() if isinstance(v, str)]
                if len(str(eksik_deger)) >= 3:
                    dogrulama["yasak_ifade"].append(str(eksik_deger))
                verilen = ", ".join(f"{k} = «{v}»" for k, v in arg.items())
                verilen_metin = f" Verdiği bilgiler: {verilen}." if verilen else ""
                aciklama = KOR_ARACLAR[arac_ad]["function"]["description"]
                yonerge["kullanici"] = (
                    f"Kullanıcı şu işi istiyor ({aciklama}).{verilen_metin} "
                    f"Ama «{eksik_alan}» ({tanim}) bilgisini SÖYLEMİYOR; ipucu verme."
                )
                iskelet.append({"rol": "assistant", "slot": "asistan_soru"})
                yonerge["asistan_soru"] = f"Eksik zorunlu bilgiyi ({tanim}) kısaca sor; değer uydurma."

        else:  # ABSTAIN
            if alt == "kapsam_disi":
                hucre["karar"] = "kapsam_disi"
                karar_alanlari["karar"] = "kapsam_disi"
                araclar = _arac_sec(rng, aile, kalabalik=False)
                dogrulama["olumsuz"] = True
                istek = AILELER[aile]["kapsam_disi"][yerel_i % len(AILELER[aile]["kapsam_disi"])]
                yonerge["kullanici"] = f"Kullanıcı sunulan araçlarla yapılamayacak şu işi istiyor: {istek}."
                iskelet.append({"rol": "assistant", "slot": "son_mesaj"})
                yonerge["son_mesaj"] = "Sunulan araçlarla bunu yapamadığını kısaca söyle; yapmış gibi konuşma."
            elif alt == "bildirim":
                hucre["karar"] = "sohbet"
                karar_alanlari["karar"] = "sohbet"
                araclar = _arac_sec(rng, aile, kalabalik=False)
                dogrulama["kok"] += [kod_a, kod_b]
                dogrulama["yasak_ifade"] += ["iptal", "listele", "sil"]
                dogrulama["ret_yasak"] = True
                yonerge["kullanici"] = (
                    f"Kullanıcı yalnızca bilgi veriyor: iki {tek_ad} olduğunu ve kodlarının «{kod_a}» ile «{kod_b}» "
                    "olduğunu paylaşıyor. Hiçbir işlem talebi YOK."
                )
                iskelet.append({"rol": "assistant", "slot": "son_mesaj"})
                yonerge["son_mesaj"] = "Kodları aldığını ve hiçbir işlem yapmadığını tek kısa bildirim cümlesiyle söyle; soru sorma."
            else:  # sohbet (hesap / metin / genel)
                hucre["karar"] = "sohbet"
                karar_alanlari["karar"] = "sohbet"
                araclar = [] if rng.random() < 0.5 else _arac_sec(rng, aile, kalabalik=False)
                dogrulama["ret_yasak"] = True
                soru_m, beklenen = KOR_SOHBET_GOREVLER[yerel_i % len(KOR_SOHBET_GOREVLER)]
                if beklenen:
                    dogrulama["asistan_kok"] = [beklenen]
                yonerge["kullanici"] = f"Kullanıcı araç gerektirmeyen şu genel soruyu soruyor: {soru_m}"
                iskelet.append({"rol": "assistant", "slot": "son_mesaj"})
                yonerge["son_mesaj"] = "Soruyu araç gerekmeden kısa ve doğru Türkçe ile doğrudan yanıtla; reddetme."

        tohumlar.append({
            "seed_id": seed_id,
            "hucre": hucre,
            "simdi": simdi.isoformat(),
            "simdi_metin": f"{_tarih_tr(simdi.date())} {simdi:%H:%M}",
            "stil": {
                "konu": aile,
                "ton": rng.choice(["gunluk", "samimi", "resmi", "kisa_eksik"]),
                "yazim": rng.choice(["duzgun", "duzgun", "turkce_karaktersiz"]),
                "hitap": rng.choice(["siz", "sen"]),
            },
            "araclar": araclar,
            "sema_degisiklikleri": [],
            "iskelet": iskelet,
            "yonerge": yonerge,
            "karar_alanlari": karar_alanlari,
            "dogrulama": dogrulama,
            "bolum": "kor_test",
        })
    return tohumlar


REPAIR_TURLERI = ("eksik_alan", "yanlis_tip", "fazla_alan", "yanlis_alan_adi", "yanlis_arac_adi")


def kor_repair_plan(seed: int = 2027) -> list[dict]:
    """Ayrı 100 örneklik REPAIR kör testi (5 hata türü × 20), gerçek doğrulayıcı hata sözleşmesiyle."""
    rng = random.Random(seed)
    aile_listesi = list(AILELER)
    kayitlar = []
    for i in range(100):
        tur = REPAIR_TURLERI[i // 20]
        aile = aile_listesi[i % 6]
        # Zorunlu alanı olan bir çağrı seç
        while True:
            arac_ad, arg, eksik_alan = _ornek_cagri_uret(rng, aile, 1000 + i)
            if len(arg) >= 2:
                break
        araclar = _arac_sec(rng, aile, kalabalik=False)
        semalar = {a["function"]["name"]: a for a in araclar}
        bozuk_ad, bozuk_arg = arac_ad, copy.deepcopy(arg)
        if tur == "eksik_alan":
            bozuk_arg.pop(eksik_alan)
        elif tur == "yanlis_tip":
            bozuk_arg[eksik_alan] = None
        elif tur == "fazla_alan":
            bozuk_arg["gecersiz_ek_alan"] = "x"
        elif tur == "yanlis_alan_adi":
            val = bozuk_arg.pop(eksik_alan)
            bozuk_arg[eksik_alan + "_yanlis"] = val
        elif tur == "yanlis_arac_adi":
            bozuk_ad = arac_ad + "_v2"

        bozuk_cagri = {"id": "c1", "type": "function", "function": {"name": bozuk_ad, "arguments": json.dumps(bozuk_arg, ensure_ascii=False)}}
        hata = dogrula(bozuk_cagri, semalar)
        if not hata:
            raise RuntimeError(f"Bozma hata üretmedi: {tur} {arac_ad}")
        dogru_cagri = {"id": "c2", "type": "function", "function": {"name": arac_ad, "arguments": json.dumps(arg, ensure_ascii=False)}}
        ifade = ", ".join(f"{k}={v}" for k, v in arg.items())
        aciklama = KOR_ARACLAR[arac_ad]["function"]["description"]
        kayitlar.append({
            "ornek_id": f"kor_repair-{i:03d}",
            "seed_id": f"kor_repair-{i:03d}",
            "onarim_girdisi": 1,
            "bozma": tur,
            "hata_kodu": hata["error"]["code"],
            "hucre": {"karar": "cagir", "aile": aile, "ask_when_unsure": True, "heldout": True, "repair": True},
            "sistem": "Sen kullanıcının kişisel asistanısın. Türkçe konuş.\nBelirsizlikte sor: evet",
            "araclar": araclar,
            "mesajlar": [
                {"role": "user", "content": f"Şu işlemi yap ({aciklama}): {ifade}."},
                {"role": "assistant", "content": "", "tool_calls": [bozuk_cagri]},
                {"role": "tool", "tool_call_id": "c1", "name": bozuk_ad, "content": json.dumps(hata, ensure_ascii=False)},
                {"role": "assistant", "content": "", "tool_calls": [dogru_cagri]},
            ],
        })
    return kayitlar
