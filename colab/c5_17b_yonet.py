"""Windows proje kökünden `python -m colab.c5_17b_yonet` ile çalışır. Colab CLI WSL içindedir.

A100 ve L4'ü önceliklendirir; T4 yalnızca `--t4-izin` açıkça verilirse denenir.
`--duman-hiz` ile 2 dakikalık en-uzun-dizi hız/VRAM sınaması yapılabilir.
"""
import argparse
import concurrent.futures
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import zipfile

from colab.c5_17b import MODEL_ID, TABAN_REV, VERI, denetle, sha

ALAN = Path("checkpoints/c5-17b")
DRIVE = Path("G:/Drive'ım/Bitirme Projesi/colab/kosular/c5-17b")
VERI_YOLU = Path("data/bulk/c5_aday/aday.jsonl")
EGITIM = Path("scripts/egitim_17b.py")


def komut(*args):
    return ["wsl.exe", "-e", "bash", "-c", 'exec "$HOME/.local/bin/colab" "$@"', "colab", *args]


def cli(*args, sure=100):
    r = subprocess.run(komut(*args), capture_output=True, text=True, encoding="utf8", timeout=sure)
    metin = (r.stdout + r.stderr).strip()
    if r.returncode:
        raise RuntimeError(metin[-450:])
    return metin


def bos():
    durum = cli("sessions")
    if "No active sessions found" not in durum:
        raise RuntimeError(f"Oturum var, otomatik tahsis durdu. {durum[:200]}")


def tahsis(*, t4_izin: bool = False, sadece_t4: bool = False):
    bos()
    if sadece_t4:
        sira = [("T4", 180)]
    else:
        sira = [("A100", 180), ("L4", 480)]
        if t4_izin:
            sira.append(("T4", 180))
    for gpu, sure in sira:
        bitis = time.monotonic() + sure
        while (kalan := bitis - time.monotonic()) > 12:
            ad = "tez-c5-17b-" + gpu.lower()
            print("Tahsis", gpu, int(kalan), flush=True)
            cmd = komut("new", "-s", ad, "--gpu", gpu)
            cmd[2:2] = ["env", "COLAB_CLI_ASSIGN_RETRIES=0",
                        f"COLAB_CLI_REQUEST_TIMEOUT={min(48, int(kalan) - 4)}"]
            try:
                r = subprocess.run(cmd, text=True, encoding="utf8", capture_output=True, timeout=70)
                yanit = r.stdout + r.stderr
            except subprocess.TimeoutExpired:
                yanit = "timeout"
            durum = cli("sessions")
            if f"[{ad}]" in durum:
                return ad
            if "No active sessions found" not in durum or not re.search(
                    "503|timed out|timeout|502|504", yanit, re.I):
                raise RuntimeError(f"Beklenmedik tahsis yanıtı ({gpu}), yeni istek gönderilmiyor: {yanit.strip()[-250:]}")
            time.sleep(min(8, max(0, bitis - time.monotonic())))
        time.sleep(max(0, bitis - time.monotonic()))
        bos()
    raise RuntimeError("A100/H100/L4 GPU bulunamadı")


def kontrol(ad: str) -> str:
    m = re.fullmatch("tez-c5-17b-(a100|h100|l4|t4)", ad)
    if not m:
        raise ValueError(ad)
    gpu = m[1].upper()
    durum = cli("sessions")
    if not any(f"[{ad}]" in s and f"Hardware: {gpu} " in s for s in durum.splitlines()):
        raise RuntimeError("Beklenen C5 1.7B oturumu bulunamadı")
    print(durum, cli("usage"), flush=True)
    return gpu


def kaydet(kaynak: Path, hedef: Path, beklenen: str):
    hedef.parent.mkdir(parents=True, exist_ok=True)
    if hedef.exists():
        if sha(hedef) != beklenen:
            raise ValueError(f"Var olan dosya farklı {hedef}")
        return
    gecici = hedef.with_suffix(".part")
    shutil.copyfile(kaynak, gecici)
    if sha(gecici) != beklenen:
        raise ValueError(f"Aktarım hatası {hedef}")
    gecici.replace(hedef)


def son_kayit():
    if (ALAN / "adaptor.json").exists() or (ALAN / "adaptor.zip").exists():
        raise RuntimeError("C5 1.7B adaptörü zaten var")
    if {p.stem for p in ALAN.glob("checkpoint-*.json")} != {p.stem for p in ALAN.glob("checkpoint-*.zip")}:
        raise ValueError("Eksik yerel devam paketi")
    return max(ALAN.glob("checkpoint-*.json"), default=None, key=lambda p: int(p.stem.split("-")[1]))


def dogrula(k: dict):
    if (k.get("veri") != VERI
            or k.get("kod") != sha(EGITIM)
            or k.get("model") != MODEL_ID
            or k.get("rev") != TABAN_REV):
        raise ValueError("Kayıt farklı deney, model veya eğitim kodu kullanıyor")
    if not re.fullmatch(r"checkpoint-[1-9][0-9]*|adaptor", k["ad"]) or not 1 <= k["parca"] <= 60:
        raise ValueError("Geçersiz kayıt")


def paketle(p: Path, *, duman: bool = False):
    if sha(VERI_YOLU) != VERI:
        raise ValueError("C5 veri özeti değişmiş")
    son = None if duman else son_kayit()
    with zipfile.ZipFile(p, "x", zipfile.ZIP_DEFLATED, compresslevel=2) as z:
        for f in (Path("colab/c5_17b.py"), EGITIM, VERI_YOLU):
            z.write(f, f.name)
        if son:
            k = json.loads(son.read_text(encoding="utf8"))
            dogrula(k)
            arsiv = son.with_suffix(".zip")
            if sha(arsiv) != k["sha"] or son.stem != k["ad"]:
                raise ValueError("Kayıt özeti farklı")
            denetle(arsiv, k["ad"], hassasiyet=k.get("hassasiyet"))
            z.write(arsiv, "devam.zip", zipfile.ZIP_STORED)
            z.write(son, "devam.json")
    print("Kaynak", son or MODEL_ID, sha(p), flush=True)


def aktar(ad: str, f: Path, yukle: bool):
    for i in range(3):
        try:
            yollar = [f.as_posix(), "/content/" + f.name]
            if yukle:
                cli("upload", "-s", ad, *yollar)
            else:
                cli("download", "-s", ad, *reversed(yollar))
            return
        except (RuntimeError, subprocess.TimeoutExpired):
            if i == 2:
                raise
            time.sleep(3)


def paralel(ad: str, dosyalar: list[Path], yukle: bool):
    with concurrent.futures.ThreadPoolExecutor(3) as ex:
        list(ex.map(lambda f: aktar(ad, f, yukle), dosyalar))


def gonder(ad: str, p: Path, gpu: str, *, duman: bool = False, yigin: int = 0, grad_ckpt_kapali: bool = False):
    parcalar = []
    with p.open("rb") as f:
        while b := f.read(6_000_000):
            yol = p.parent / f"c5-17b-{len(parcalar):03}.bin"
            yol.write_bytes(b)
            parcalar.append(yol)
    paralel(ad, parcalar, True)
    ortam = {"C5_17B_GPU": gpu, "HF_HUB_DISABLE_PROGRESS_BARS": "1"}
    if duman:
        ortam["C5_17B_DUMAN"] = "1"
    if yigin:
        ortam["C5_17B_YIGIN"] = str(yigin)
    if grad_ckpt_kapali:
        ortam["C5_17B_GRAD_CKPT"] = "0"
    baslat = p.parent / "calistir.py"
    baslat.write_text(f'''import hashlib, os, subprocess, sys, zipfile
from pathlib import Path
k = Path("/content")
paket = k / "c5-17b.zip"
with paket.open("wb") as f:
    for i in range({len(parcalar)}):
        f.write((k / ("c5-17b-%03d.bin" % i)).read_bytes())
if hashlib.sha256(paket.read_bytes()).hexdigest() != "{sha(p)}":
    raise ValueError("Paket doğrulanamadı")
alan = k / "tez-c5-17b"
alan.mkdir()
with zipfile.ZipFile(paket) as z:
    z.extractall(alan)
from importlib.metadata import version, PackageNotFoundError
try:
    if version("torchao") == "0.10.0":
        subprocess.run([sys.executable, "-m", "pip", "uninstall", "-y", "torchao"], check=True)
except PackageNotFoundError:
    pass
ek = {json.dumps(ortam)}
with subprocess.Popen([sys.executable, "-u", "c5_17b.py"], cwd=alan,
        env=dict(os.environ, **ek),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as egitim:
    for s in egitim.stdout:
        print(s.rstrip(), flush=True)
    if egitim.wait():
        raise RuntimeError("C5 1.7B başarısız")
print("C5_17B_TAMAM", flush=True)
''', encoding="utf8")
    return baslat


def indir(ad: str, dizin: Path) -> str:
    bilgi = dizin / "c5-17b-son.json"
    aktar(ad, bilgi, False)
    k = json.loads(bilgi.read_text(encoding="utf8"))
    dogrula(k)
    isim = k["ad"]
    arsiv = ALAN / (isim + ".zip")
    if not arsiv.exists():
        parcalar = [dizin / f"{isim}.{i:03}.bin" for i in range(k["parca"])]
        paralel(ad, parcalar, False)
        p = dizin / "yeni.zip"
        with p.open("wb") as f:
            for parca in parcalar:
                f.write(parca.read_bytes())
                parca.unlink()
        denetle(p, isim, hassasiyet=k.get("hassasiyet"))
        kaydet(p, arsiv, k["sha"])
    if sha(arsiv) != k["sha"]:
        raise ValueError("Arşiv özeti farklı")
    kaydet(bilgi, arsiv.with_suffix(".json"), sha(bilgi))
    print("Yerelde doğrulandı", isim, flush=True)
    kaydet(arsiv, DRIVE / arsiv.name, k["sha"])
    kaydet(bilgi, DRIVE / (isim + ".json"), sha(bilgi))
    print("Drive klasöründe doğrulandı", isim, flush=True)
    return isim


def esitle():
    bilgi = ALAN / "adaptor.json"
    k = json.loads(bilgi.read_text(encoding="utf8"))
    dogrula(k)
    if k["ad"] != "adaptor":
        raise ValueError("Adaptör bekleniyor")
    arsiv = ALAN / "adaptor.zip"
    if sha(arsiv) != k["sha"]:
        raise ValueError("Yerel adaptör özeti farklı")
    denetle(arsiv, "adaptor", hassasiyet=k.get("hassasiyet"))
    kaydet(arsiv, DRIVE / "adaptor.zip", k["sha"])
    kaydet(bilgi, DRIVE / bilgi.name, sha(bilgi))


def _hedef_gpu_hassasiyet(gpu: str) -> str:
    return "bf16" if gpu.upper() in {"A100", "H100", "L4", "A10"} else "fp16"


def _durdur_ve_dogrula(ad: str) -> tuple[bool, str]:
    """Oturumu durdurmayı dener ve sessions çıktısıyla gerçekten kapandığını doğrular."""
    hata_mesaji = ""
    try:
        print(cli("stop", "-s", ad), flush=True)
    except (RuntimeError, subprocess.TimeoutExpired) as exc:
        hata_mesaji = str(exc)
        print("Oturum durdurma uyarısı", exc, flush=True)
    try:
        durum = cli("sessions")
    except (RuntimeError, subprocess.TimeoutExpired) as exc:
        return False, f"durum doğrulanamadı: {exc}"
    if f"[{ad}]" in durum:
        return False, hata_mesaji or "oturum hâlâ açık görünüyor"
    return True, "kapandı"


def _son_kaydi_kurtar(ad: str, dizin: Path, beklenen_ad: str, deneme: int = 2) -> str | None:
    """CLI hata verse bile yayınlanmış son uzak kaydı sınırlı tekrarla yerel+Drive'a kurtarır."""
    son_hata = None
    for i in range(deneme):
        try:
            isim = indir(ad, dizin)
            if isim == beklenen_ad or isim == "adaptor":
                return isim
        except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile,
                RuntimeError, subprocess.TimeoutExpired) as exc:
            son_hata = exc
            if i + 1 < deneme:
                time.sleep(2)
    print(f"Son kayıt ({beklenen_ad}) kurtarılamadı: {son_hata}", flush=True)
    return None


def calistir(
    ad: str,
    dizin: Path,
    *,
    duman: bool = False,
    yigin: int = 0,
    grad_ckpt_kapali: bool = False,
    kendisi_acti: bool = True,
) -> bool:
    kapandi = False
    tamam = False
    kurtarilamayan_kayit = None
    try:
        gpu = kontrol(ad)
        p = dizin / "girdi.zip"
        if not duman and p.exists():
            with zipfile.ZipFile(p) as z:
                if "devam.json" in z.namelist():
                    dk = json.loads(z.read("devam.json").decode("utf8"))
                    hedef_h = _hedef_gpu_hassasiyet(gpu)
                    if dk.get("hassasiyet") and dk["hassasiyet"] != hedef_h:
                        raise ValueError(
                            f"Yerel devam kaydı ({dk['hassasiyet']}) hedef GPU ({gpu}/{hedef_h}) ile uyumsuz"
                        )
        print(cli("install", "-s", ad, "transformers==5.22.0", "peft==0.21.2", "accelerate==1.15.0",
                  sure=300)[-200:], flush=True)
        baslat = gonder(ad, p, gpu, duman=duman, yigin=yigin, grad_ckpt_kapali=grad_ckpt_kapali)
        deneme = dizin / "c5-17b-000.bin"
        beklenen = sha(deneme)
        deneme.unlink()
        aktar(ad, deneme, False)
        if sha(deneme) != beklenen:
            raise ValueError("İndirme sınaması geçmedi")
        print("Colab çift yönlü aktarım doğrulandı", flush=True)
        tamam = False
        son = None
        son_yayin = None
        with subprocess.Popen(komut("exec", "-s", ad, "--timeout", "1800", "-f", baslat.as_posix()),
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                              encoding="utf8", errors="replace") as islem:
            for satir in islem.stdout:
                print(satir.rstrip(), flush=True)
                eslesme = re.search(r"C5_17B_KAYIT (checkpoint-\d+|adaptor)", satir)
                if not duman and eslesme:
                    son_yayin = eslesme.group(1)
                    try:
                        son = indir(ad, dizin)
                    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile,
                            RuntimeError, subprocess.TimeoutExpired) as exc:
                        print("Aktarım uyarısı", exc, flush=True)
                if satir.strip() == "C5_17B_TAMAM":
                    tamam = True
            kod = islem.wait()
        if duman:
            if kendisi_acti:
                kapandi, sebep = _durdur_ve_dogrula(ad)
                if not kapandi:
                    raise RuntimeError(f"Duman oturumu kapatılamadı/doğrulanamadı ({ad}): {sebep}")
            return not kod and tamam
        if kod or not tamam:
            print("Çıkış doğrulanmadı", kod, flush=True)
            if son_yayin and son != son_yayin:
                kurtarilan = _son_kaydi_kurtar(ad, dizin, son_yayin)
                if kurtarilan:
                    son = kurtarilan
                else:
                    kurtarilamayan_kayit = son_yayin
                    raise RuntimeError(
                        f"Yayınlanan son kayıt ({son_yayin}) kurtarılamadı; oturum {ad} korunuyor"
                    )
            if kendisi_acti:
                kapandi, sebep = _durdur_ve_dogrula(ad)
                if not kapandi:
                    raise RuntimeError(f"Hatalı oturum kapatılamadı ({ad}): {sebep}")
            return False
        if son != "adaptor" and indir(ad, dizin) != "adaptor":
            raise RuntimeError("Son adaptör indirilemedi, oturumu kontrol edin")
        if kendisi_acti:
            kapandi, sebep = _durdur_ve_dogrula(ad)
            if not kapandi:
                raise RuntimeError(f"Adaptör doğrulandı ancak GPU oturumu ({ad}) kapanmadı: {sebep}")
        return True
    finally:
        if kendisi_acti and not kapandi and not tamam and kurtarilamayan_kayit is None:
            _durdur_ve_dogrula(ad)


def main():
    import msvcrt
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--oturum", help="Önceden tahsis edilen boş C5 1.7B oturumu")
    parser.add_argument("--esitle", action="store_true", help="GPU açmadan son adaptörü Drive klasörüne kopyala")
    parser.add_argument("--duman-hiz", action="store_true", help="2 dakikalık en-uzun-dizi hız/VRAM sınaması")
    parser.add_argument("--t4-izin", action="store_true", help="A100/L4 yoksa T4'e düşmeye izin ver")
    parser.add_argument("--sadece-t4", action="store_true", help="A100/L4 beklemeden doğrudan T4 tahsis et")
    parser.add_argument("--yigin", type=int, default=0, help="Mikro yığın boyutu (0 = GPU'ya göre otomatik)")
    parser.add_argument("--grad-ckpt-kapali", action="store_true", help="Gradient checkpointing kapat")
    args = parser.parse_args()
    ALAN.mkdir(parents=True, exist_ok=True)
    DRIVE.mkdir(parents=True, exist_ok=True)
    with (ALAN / "aktif.lock").open("a+b") as kilit:
        kilit.seek(0)
        msvcrt.locking(kilit.fileno(), msvcrt.LK_NBLCK, 1)
        if args.esitle:
            esitle()
            return
        if not args.duman_hiz:
            mevcut_son = son_kayit()
            if mevcut_son and args.sadece_t4:
                mk = json.loads(mevcut_son.read_text(encoding="utf8"))
                if mk.get("hassasiyet") and mk["hassasiyet"] != "fp16":
                    raise ValueError(f"Tahsis öncesi red: {mk['hassasiyet']} devam kaydı --sadece-t4 (fp16) ile uyumsuz")
        if sha(VERI_YOLU) != VERI:
            raise ValueError("Veri özeti farklı")
        deneme_sayisi = 1 if args.duman_hiz else 6
        for deneme in range(deneme_sayisi):
            with tempfile.TemporaryDirectory(dir=ALAN) as td:
                dizin = Path(td).resolve().relative_to(Path.cwd())
                paketle(dizin / "girdi.zip", duman=args.duman_hiz)
                kendisi_acti = not (not deneme and bool(args.oturum))
                ad = args.oturum if not kendisi_acti else tahsis(
                    t4_izin=args.t4_izin, sadece_t4=args.sadece_t4,
                )
                try:
                    if calistir(ad, dizin, duman=args.duman_hiz, yigin=args.yigin,
                                grad_ckpt_kapali=args.grad_ckpt_kapali, kendisi_acti=kendisi_acti):
                        print("C5 1.7B bitti", cli("usage"), flush=True)
                        return
                except (RuntimeError, subprocess.TimeoutExpired) as e:
                    print("Oturum hatası", e, flush=True)
            if args.duman_hiz:
                raise RuntimeError("Duman hız sınaması başarısız")
            time.sleep(15)
            bos()
            time.sleep(15)
            bos()
            if not son_kayit():
                raise RuntimeError("Henüz doğrulanmış kayıt yok, baştan eğitim tekrarlanmadı")
        raise RuntimeError("Otomatik geri dönüş sınırına ulaşıldı")


if __name__ == "__main__":
    main()
