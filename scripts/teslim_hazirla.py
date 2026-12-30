"""Danışman teslimi için düzenli Drive teslim klasörü, SHA256SUMS ve e-posta taslağı üretir.

Kullanım:
    python -X utf8 -m scripts.teslim_hazirla --hedef "G:/Drive'ım/Bitirme Projesi/TESLIM-2026-12-31"
"""
import argparse
import hashlib
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def sha256(p: Path) -> str:
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def kopyala(kaynak: Path, hedef: Path) -> bool:
    if not kaynak.exists():
        return False
    hedef.parent.mkdir(parents=True, exist_ok=True)
    if hedef.exists() and hedef.stat().st_size == kaynak.stat().st_size and sha256(hedef) == sha256(kaynak):
        return True
    gecici = hedef.with_name(hedef.name + ".part")
    shutil.copy2(kaynak, gecici)
    gecici.replace(hedef)
    return True


def _manifest_yollari(manifest_yol: Path) -> set[str]:
    yollar: set[str] = set()
    for satir in manifest_yol.read_text(encoding="utf8").splitlines():
        satir = satir.strip()
        if not satir or "  " not in satir:
            continue
        _, rel = satir.split("  ", 1)
        rel = rel.strip().replace("\\", "/")
        if rel:
            yollar.add(rel)
    return yollar


def hazirla(hedef_kok: Path, *, kismi_izin: bool = False) -> dict:
    # 1. Önce tam kaynak envanterini topla; hedefe dokunmadan eksikleri yakala (#49)
    plan: list[tuple[Path, str]] = []
    eksik: list[str] = []

    def ekle(kaynak: Path, alt_yol: str):
        if kaynak.exists():
            plan.append((kaynak, alt_yol.replace("\\", "/")))
        else:
            eksik.append(str(kaynak))

    # 1. Raporlar ve sunum
    for yol, alt in [
        (ROOT / "Raporlar/04-final/Final-Raporu.md", "01-Rapor-ve-Sunum/Final-Raporu.md"),
        (ROOT / "Raporlar/04-final/231307121_MustafaKeremÇekici_FinalRaporu.pdf", "01-Rapor-ve-Sunum/231307121_MustafaKeremÇekici_FinalRaporu.pdf"),
        (ROOT / "Raporlar/04-final/Sunum-Notlari.md", "01-Rapor-ve-Sunum/Sunum-Notlari.md"),
        (ROOT / "Raporlar/02-ara-rapor/231307121_MustafaKeremÇekici_Rapor2.pdf", "01-Rapor-ve-Sunum/231307121_MustafaKeremÇekici_Rapor2.pdf"),
        (ROOT / "Raporlar/01-ara-rapor/231307121_MustafaKeremÇekici_Rapor1.pdf", "01-Rapor-ve-Sunum/231307121_MustafaKeremÇekici_Rapor1.pdf"),
        (ROOT / "docs/zaman-cizelgesi.md", "01-Rapor-ve-Sunum/zaman-cizelgesi.md"),
        (ROOT / "docs/hipotezler.md", "01-Rapor-ve-Sunum/hipotezler.md"),
    ]:
        ekle(yol, alt)

    # 2. Analiz ve değerlendirme belgeleri
    for ad in (
        "c4-karsilastirma.md", "c4-ek-deneyler.md", "c5-tani.md", "c5-veri.md",
        "c5-sonuc.md", "c5-17b-sonuc.md", "kor-test-karti.md", "kor-test-sonuc.md",
        "katman-ablasyon.md", "genel-yetenek.md", "demo-kiyas.md", "olcum-v2.md", "veri_karti.md",
    ):
        p = ROOT / "docs" / ad
        if p.exists():
            ekle(p, f"02-Analiz-ve-Sonuc-Raporlari/{ad}")

    # 3. Kilitli kör test + C5 veri özetleri ve insan doğrulama formu
    for ad in ("kor_test_v1.jsonl", "kor_repair_v1.jsonl", "insan_dogrulama_150.md", "SHA256SUMS.json"):
        ekle(ROOT / "data/kor_test" / ad, f"03-Veri-Setleri/kor_test/{ad}")
    ekle(ROOT / "data/bulk/c5_aday/aday.jsonl", "03-Veri-Setleri/c5_egitim_verisi/aday.jsonl")
    ekle(ROOT / "data/genel/genel_v1.jsonl", "03-Veri-Setleri/genel_v1.jsonl")
    ekle(ROOT / "data/bulk/niyet_tani.jsonl", "03-Veri-Setleri/niyet_tani.jsonl")
    ekle(ROOT / "data/bulk/onarim_tani.jsonl", "03-Veri-Setleri/onarim_tani.jsonl")

    # 4. Eğitilmiş LoRA adaptörleri (C4 0.6B, C5 0.6B, C5 1.7B) - zorunlu
    for klasor in ("c4-06b", "c5-06b", "c5-17b"):
        for ad in ("adaptor.zip", "adaptor.json"):
            ekle(ROOT / "checkpoints" / klasor / ad, f"04-Modeller-ve-Adaptorler/{klasor}/{ad}")

    # 5. Kör test ham ölçüm raporları (.md ve .jsonl)
    kor_runs = ROOT / "runs/kor_test"
    if kor_runs.exists():
        for f in sorted(kor_runs.iterdir()):
            if f.is_file() and f.suffix in (".md", ".jsonl"):
                ekle(f, f"05-Kor-Test-Ciktilari/{f.name}")
    else:
        eksik.append(str(kor_runs))

    if eksik and not kismi_izin:
        raise FileNotFoundError(f"Teslim paketinde zorunlu dosyalar eksik (--kismi-izin verilmedi): {eksik}")

    # 2. Hedef sahiplik denetimi (#48): dolu ama teslim manifesti olmayan klasöre dokunma
    eski_yonetilen: set[str] = set()
    if hedef_kok.exists() and any(hedef_kok.iterdir()):
        eski_manifest = hedef_kok / "SHA256SUMS.txt"
        if not eski_manifest.is_file():
            raise FileExistsError(
                f"Hedef dizin boş değil ve bu paketleyiciye ait SHA256SUMS.txt içermiyor: {hedef_kok}"
            )
        eski_yonetilen = _manifest_yollari(eski_manifest)

    # 3. Geçici staging dizininde tüm paketi hazırlayıp hash doğrula (#49)
    with tempfile.TemporaryDirectory(prefix="teslim_stage_") as td:
        stage = Path(td)
        yeni_yonetilen: set[str] = set()
        ozet_satirlar: list[str] = []
        for kaynak, alt in sorted(plan, key=lambda x: x[1]):
            beklenen_sha = sha256(kaynak)
            hedef_stage = stage / alt
            kopyala(kaynak, hedef_stage)
            if sha256(hedef_stage) != beklenen_sha:
                raise RuntimeError(f"Staging bütünlük doğrulaması başarısız: {alt}")
            yeni_yonetilen.add(alt)
            ozet_satirlar.append(f"{beklenen_sha}  {alt}")

        (stage / "SHA256SUMS.txt").write_text("\n".join(ozet_satirlar) + "\n", encoding="utf8")

        readme = f"""Bitirme Tezi Teslim Paketi - Mustafa Kerem Çekici (231307121)
Danışman: Doç. Dr. Zeynep Hilal Kilimci
Tarih: {datetime.now().strftime('%Y-%m-%d %H:%M')}
GitHub Deposu: https://github.com/Sayicon/turkce-arac-cagirma-tezi (dal: main)

Klasör Yapısı:
- 01-Rapor-ve-Sunum/          : Final Raporu (PDF + MD), Sunum Notları, 1. ve 2. Ara Raporlar, Hipotezler
- 02-Analiz-ve-Sonuc-Raporlari/ : C4/C5 0,6B & 1,7B geliştirme kıyasları, Nihai Kör Test raporu, Katman ablasyonu, Genel yetenek
- 03-Veri-Setleri/            : Kilitli Kör Test (600 ana + 100 REPAIR + 150 insan doğrulama formu + SHA256SUMS.json), C5 eğitim verisi (60.947 satır)
- 04-Modeller-ve-Adaptorler/  : Doğrulanmış LoRA adaptörleri (C4 0,6B, C5 0,6B, C5 1,7B) + manifest JSON'ları
- 05-Kor-Test-Ciktilari/      : Tek kullanımlık kör test ham ölçüm günlükleri (.jsonl) ve özet raporları (.md)
- SHA256SUMS.txt              : Bu paketteki tüm dosyaların SHA-256 bütünlük özetleri
"""
        (stage / "README_TESLIM.txt").write_text(readme, encoding="utf8")

        eposta = """Kime: [DANISMAN_EPOSTA]
Konu: Bitirme Tezi Teslimi - Mustafa Kerem Çekici (231307121) - Kodlar, Veri Setleri, Rapor ve Sonuçlar

Sayın Hocam,

"Türkçe Araç Çağıran Küçük Dil Modellerinde Güvenilir Karar Verme: Ne Zaman Çağırmalı, Ne Zaman Sormalı?" başlıklı bitirme tezime ait tüm kodlar, veri setleri, eğitilmiş model adaptörleri, değerlendirme sonuçları ve final raporu aşağıda paylaşılmıştır. Google Drive teslim klasörü için görüntüleme/indirme yetkisi tanımlanmıştır:

1. Google Drive Teslim Klasörü (Final Raporu PDF, Sunum, Veri Setleri, Adaptörler, Kör Test Çıktıları ve SHA256SUMS):
   [DRIVE_TESLIM_KLASOR_LINKI]

2. GitHub Kod Deposu (tüm eğitim/değerlendirme kodları, 154 birim testi, çalışma zamanı güvenlik katmanı ve deney belgeleri):
   https://github.com/Sayicon/turkce-arac-cagirma-tezi

Klasör içinde:
- 01-Rapor-ve-Sunum/231307121_MustafaKeremÇekici_FinalRaporu.pdf (nihai rapor)
- 02-Analiz-ve-Sonuc-Raporlari/kor-test-sonuc.md (tek kullanımlık 600+100 kör test, 6 ölçüt, 3×3 karışıklık matrisleri, %95 GA ve güvenlik katmanı ablasyonu)
- 03-Veri-Setleri/kor_test/ (6 görülmemiş araç ailesi, 600 ana + 100 REPAIR + 150 insan doğrulama formu + SHA256SUMS.json)
- 04-Modeller-ve-Adaptorler/ (C4 0,6B, C5 0,6B ve C5 1,7B LoRA adaptörleri)

31 Aralık Perşembe saat 12:00'de odanızda canlı çevrimdışı demo ile birlikte sunum için hazır olacağım.

Saygılarımla,
Mustafa Kerem Çekici
231307121 - Kocaeli Üniversitesi Bilişim Sistemleri Mühendisliği
"""
        (stage / "HOCA_EPOSTA_TASLAGI.txt").write_text(eposta, encoding="utf8")

        # 4. Doğrulanmış staging dosyalarını hedefe yayınla
        hedef_kok.mkdir(parents=True, exist_ok=True)
        for rel in sorted(yeni_yonetilen):
            kopyala(stage / rel, hedef_kok / rel)
        for meta in ("README_TESLIM.txt", "HOCA_EPOSTA_TASLAGI.txt", "SHA256SUMS.txt"):
            kopyala(stage / meta, hedef_kok / meta)

        # 5. Yalnız eski manifestin açıkça sahiplendiği artık dosyaları temizle; bilinmeyen dosyalara ASLA dokunma (#48)
        hedef_kok_res = hedef_kok.resolve()
        for rel in sorted(eski_yonetilen - yeni_yonetilen):
            aday = (hedef_kok / rel).resolve()
            if aday.is_relative_to(hedef_kok_res) and aday.is_file():
                aday.unlink()

    return {"kopyalanan": len(yeni_yonetilen), "eksik": eksik, "hedef": str(hedef_kok)}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--hedef", type=Path, default=Path("G:/Drive'ım/Bitirme Projesi/TESLIM-2026-12-31"))
    p.add_argument("--kismi-izin", action="store_true", help="Eksik dosyalar varken kısmi paket üret")
    a = p.parse_args()
    sonuc = hazirla(a.hedef, kismi_izin=a.kismi_izin)
    print(f"Teslim paketi hazır: {sonuc['hedef']} ({sonuc['kopyalanan']} dosya; eksik: {len(sonuc['eksik'])})")
