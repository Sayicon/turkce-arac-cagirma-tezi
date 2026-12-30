"""Windows proje kökünden python -m colab.c4_yonet ile çalışır. Colab CLI WSL içindedir."""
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

from colab.c4 import VERI, denetle, sha

ALAN = Path("checkpoints/c4-06b")
DRIVE = Path("G:/Drive'ım/Bitirme Projesi/colab/kosular/c4-06b")
VERI_YOLU = Path("data/bulk/c4_aday/aday.jsonl")
EGITIM = Path("scripts/egitim.py")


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


def tahsis():
    bos()
    for gpu, sure in (("A100", 240), ("L4", 360), ("T4", 100)):
        bitis = time.monotonic() + sure
        while (kalan := bitis - time.monotonic()) > 12:
            ad = "tez-c4-" + gpu.lower()
            print("Tahsis", gpu, int(kalan), flush=True)
            cmd = komut("new", "-s", ad, "--gpu", gpu)
            cmd[2:2] = ["env", "COLAB_CLI_ASSIGN_RETRIES=0",
                        f"COLAB_CLI_REQUEST_TIMEOUT={min(48, int(kalan)-4)}"]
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
                raise RuntimeError("Beklenmedik tahsis yanıtı, yeni istek gönderilmiyor")
            time.sleep(min(8, max(0, bitis - time.monotonic())))
        time.sleep(max(0, bitis - time.monotonic()))
        bos()
    raise RuntimeError("GPU bulunamadı")


def kontrol(ad):
    m = re.fullmatch("tez-c4-(a100|l4|t4)", ad)
    if not m:
        raise ValueError(ad)
    gpu = m[1].upper()
    durum = cli("sessions")
    if not any(f"[{ad}]" in s and f"Hardware: {gpu} " in s for s in durum.splitlines()):
        raise RuntimeError("Beklenen C4 oturumu bulunamadı")
    print(durum, cli("usage"), flush=True)
    return gpu


def kaydet(kaynak, hedef, beklenen):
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
        raise RuntimeError("C4 adaptörü zaten var")
    if {p.stem for p in ALAN.glob("checkpoint-*.json")} != {p.stem for p in ALAN.glob("checkpoint-*.zip")}:
        raise ValueError("Eksik yerel devam paketi")
    return max(ALAN.glob("checkpoint-*.json"), default=None, key=lambda p: int(p.stem.split("-")[1]))


def dogrula(k):
    if k["veri"] != VERI or k["kod"] != sha(EGITIM):
        raise ValueError("Kayıt farklı veri veya eğitim kodu kullanıyor")
    if not re.fullmatch(r"checkpoint-[1-9][0-9]*|adaptor", k["ad"]) or not 1 <= k["parca"] <= 30:
        raise ValueError("Geçersiz kayıt")


def paketle(p):
    if sha(VERI_YOLU) != VERI:
        raise ValueError("C4 veri özeti değişmiş")
    son = son_kayit()
    with zipfile.ZipFile(p, "x", zipfile.ZIP_DEFLATED, compresslevel=2) as z:
        for f in (Path("colab/c3.py"), Path("colab/c4.py"), EGITIM, VERI_YOLU):
            z.write(f, f.name)
        if son:
            k = json.loads(son.read_text())
            dogrula(k)
            arsiv = son.with_suffix(".zip")
            if sha(arsiv) != k["sha"] or son.stem != k["ad"]:
                raise ValueError("Kayıt özeti farklı")
            denetle(arsiv, k["ad"])
            z.write(arsiv, "devam.zip", zipfile.ZIP_STORED)
            z.write(son, "devam.json")
    print("Kaynak", son or "Qwen3-0.6B", sha(p), flush=True)


def aktar(ad, f, yukle):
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


def paralel(ad, dosyalar, yukle):
    with concurrent.futures.ThreadPoolExecutor(3) as ex:
        list(ex.map(lambda f: aktar(ad, f, yukle), dosyalar))


def gonder(ad, p, gpu):
    parcalar = []
    with p.open("rb") as f:
        while b := f.read(6_000_000):
            yol = p.parent / f"c4-{len(parcalar):03}.bin"
            yol.write_bytes(b)
            parcalar.append(yol)
    paralel(ad, parcalar, True)
    baslat = p.parent / "calistir.py"
    baslat.write_text(f'''import hashlib, os, subprocess, sys, zipfile
from pathlib import Path
k = Path("/content")
paket = k / "c4.zip"
with paket.open("wb") as f:
    for i in range({len(parcalar)}):
        f.write((k / ("c4-%03d.bin" % i)).read_bytes())
if hashlib.sha256(paket.read_bytes()).hexdigest() != "{sha(p)}":
    raise ValueError("Paket doğrulanamadı")
alan = k / "tez-c4"
alan.mkdir()
with zipfile.ZipFile(paket) as z:
    z.extractall(alan)
from importlib.metadata import version, PackageNotFoundError
try:
    if version("torchao") == "0.10.0":
        subprocess.run([sys.executable, "-m", "pip", "uninstall", "-y", "torchao"], check=True)
except PackageNotFoundError:
    pass
with subprocess.Popen([sys.executable, "-u", "c4.py"], cwd=alan,
        env=dict(os.environ, C4_GPU="{gpu}", HF_HUB_DISABLE_PROGRESS_BARS="1"),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as egitim:
    for s in egitim.stdout:
        print(s.rstrip(), flush=True)
    if egitim.wait():
        raise RuntimeError("C4 başarısız")
print("C4_TAMAM", flush=True)
''', encoding="utf8")
    return baslat


def indir(ad, dizin):
    bilgi = dizin / "c4-son.json"
    aktar(ad, bilgi, False)
    k = json.loads(bilgi.read_text())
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
        denetle(p, isim)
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
    k = json.loads(bilgi.read_text())
    dogrula(k)
    if k["ad"] != "adaptor":
        raise ValueError("Adaptör bekleniyor")
    arsiv = ALAN / "adaptor.zip"
    if sha(arsiv) != k["sha"]:
        raise ValueError("Yerel adaptör özeti farklı")
    denetle(arsiv, "adaptor")
    kaydet(arsiv, DRIVE / "adaptor.zip", k["sha"])
    kaydet(bilgi, DRIVE / bilgi.name, sha(bilgi))


def calistir(ad, dizin):
    gpu = kontrol(ad)
    p = dizin / "girdi.zip"
    print(cli("install", "-s", ad, "transformers==5.22.0", "peft==0.21.2", "accelerate==1.15.0",
              sure=300)[-200:], flush=True)
    baslat = gonder(ad, p, gpu)
    # Eğitim öncesi gerçek bir gidiş-dönüş ile aktarım yolunu sına.
    deneme = dizin / "c4-000.bin"
    beklenen = sha(deneme)
    deneme.unlink()
    aktar(ad, deneme, False)
    if sha(deneme) != beklenen:
        raise ValueError("İndirme sınaması geçmedi")
    print("Colab çift yönlü aktarım doğrulandı", flush=True)
    tamam = False
    son = None
    with subprocess.Popen(komut("exec", "-s", ad, "--timeout", "1800", "-f", baslat.as_posix()),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                          encoding="utf8", errors="replace") as islem:
        for satir in islem.stdout:
            print(satir.rstrip(), flush=True)
            if re.search(r"C4_KAYIT (?:checkpoint-\d+|adaptor)", satir):
                try:
                    son = indir(ad, dizin)
                except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile, RuntimeError, subprocess.TimeoutExpired) as exc:
                    print("Aktarım uyarısı", exc, flush=True)
            if satir.strip() == "C4_TAMAM":
                tamam = True
        kod = islem.wait()
    if kod or not tamam:
        # Bir ağ hatasında uzak süreç hâlâ çalışabilir. İkinci iş başlatma.
        print("Çıkış doğrulanmadı", kod, flush=True)
        return False
    if son != "adaptor" and indir(ad, dizin) != "adaptor":
        raise RuntimeError("Son adaptör indirilemedi, oturumu kontrol edin")
    print(cli("stop", "-s", ad), flush=True)
    return True


def main():
    import msvcrt
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--oturum", help="Önceden bu iş için tahsis edilen boş C4 oturumu")
    parser.add_argument("--esitle", action="store_true", help="GPU açmadan son adaptörü Drive klasörüne kopyala")
    args = parser.parse_args()
    ALAN.mkdir(parents=True, exist_ok=True)
    DRIVE.mkdir(parents=True, exist_ok=True)
    with (ALAN / "aktif.lock").open("a+b") as kilit:
        kilit.seek(0)
        msvcrt.locking(kilit.fileno(), msvcrt.LK_NBLCK, 1)
        if args.esitle:
            esitle()
            return
        son_kayit()
        if sha(VERI_YOLU) != VERI:
            raise ValueError("Veri özeti farklı")
        # Yalnız sunucu oturumu gerçekten kaybolmuşsa, en fazla iki yeni tahsis.
        for deneme in range(3):
            with tempfile.TemporaryDirectory(dir=ALAN) as td:
                dizin = Path(td).resolve().relative_to(Path.cwd())
                paketle(dizin / "girdi.zip")
                ad = args.oturum if not deneme and args.oturum else tahsis()
                try:
                    if calistir(ad, dizin):
                        print("C4 bitti", cli("usage"), flush=True)
                        return
                except (RuntimeError, subprocess.TimeoutExpired) as e:
                    print("Oturum hatası", e, flush=True)
            time.sleep(15)
            bos()
            time.sleep(15)
            bos()
            if not son_kayit():
                raise RuntimeError("Henüz doğrulanmış kayıt yok, baştan eğitim tekrarlanmadı")
        raise RuntimeError("Otomatik geri dönüş sınırına ulaşıldı")


if __name__ == "__main__":
    main()
