# Türkçe Araç Çağıran Küçük Dil Modellerinde Güvenilir Karar Verme

**Kocaeli Üniversitesi - Bilişim Sistemleri Mühendisliği Bitirme Tezi (Aralık 2026)**  
**Öğrenci:** Mustafa Kerem Çekici (231307121) · **Danışman:** Doç. Dr. Zeynep Hilal Kilimci

Bu depo, yerel donanımda (4 GB VRAM, çevrimdışı) çalışabilen küçük Türkçe dil modellerinin (`Qwen3-0.6B` ve `Qwen3-1.7B`) ne zaman araç çağıracağını (**CALL**), bilgi eksikse ne zaman soru soracağını (**ASK**), araç gerekmediğinde veya yetkisi yoksa ne zaman kaçınacağını (**ABSTAIN**) ve araç hata verdiğinde nasıl onaracağını (**REPAIR**) öğreten ve ölçen çalışma zamanı, veri üretim/doğrulama ve değerlendirme kodlarını içerir.

## Kilitli Tek Kullanımlık Kör Test Özeti (600 Ana + 100 REPAIR · 6 Görülmemiş Aile)

| Model | Davranış Doğruluğu | Tam Doğru Çağrı | Sorma Kapsaması | Soru Yerine Çağrı ↓ | Kaçınma (ABSTAIN) | Şema Geçerliliği | REPAIR |
|---|---:|---:|---:|---:|---:|---:|---:|
| Taban 0,6B | %62,8 | %79,2 | %12,8 | %46,1 | %85,0 | %99,7 | %31,0 |
| C4 0,6B | %73,5 | %74,6 | %38,3 | %61,7 | %75,0 | %99,7 | %94,0 |
| **C5 0,6B** | **%88,3** | **%93,8** | **%83,9** | **%15,6** | **%99,4** | **%100,0** | **%90,0** |
| Taban 1,7B | %73,7 | %91,7 | %36,1 | %21,7 | %81,7 | %100,0 | %76,0 |
| **C5 1,7B** | **%92,0** | **%97,5** | **%97,8** | **%2,2** | **%100,0** | **%100,0** | **%92,0** |

## Klasör Yapısı

- `harness/` - Karar-kodlu tohum üretici, şema doğrulayıcı ve güvenlik katmanı (`calisma.py`), ölçüm/bootstrap motoru (`olcum.py`), 6 ailelik kör test şemaları (`kor_test.py`)
- `scripts/` - C4/C5 veri temizleme/birleştirme, LoRA SFT eğitim (`egitim.py`, `egitim_17b.py`), GGUF dönüştürme (`adaptor_gguf.py`), kör test ölçüm ve güvenlik katmanı ablasyonu (`katman_ablasyon.py`), çevrimdışı demo (`demo_kiyas.py`)
- `colab/` - SHA-256 doğrulamalı Colab GPU eğitim başlatıcı ve yöneticileri
- `tests/` - Otomatik birim ve regresyon testleri (`pytest`)
- `specs/02-arac-seti.md` - Çekirdek 17 kişisel asistan aracının JSON Schema sözleşmesi (`harness/tools.py` tarafından okunur)
- `data/` - Bağımsız geliştirme parçaları, genel yetenek kümesi (`genel_v1.jsonl`) ve kilitli kör test SHA-256 manifesti (`SHA256SUMS.json`)

## Kurulum ve Test

```bash
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"
.venv/Scripts/pytest -q
```

## Çevrimdışı Canlı Demo (`Taban 1,7B` vs `C5 1,7B`)

```bash
python -X utf8 -m scripts.demo_kiyas \
  --taban /yol/Qwen3-1.7B-Q8_0.gguf \
  --egitilmis /yol/Qwen3-1.7B-c5_sft-Q8_0.gguf
```

## Veri Setleri, Adaptörler ve Final Raporu

Büyük ikili dosyalar (60.947 satırlık C5 eğitim verisi, C4/C5 0,6B ve C5 1,7B LoRA adaptörleri, kilitli kör test seti/çıktıları ve Final Raporu PDF) tez teslim Google Drive paketinde SHA-256 doğrulama listesiyle birlikte paylaşılmaktadır.
