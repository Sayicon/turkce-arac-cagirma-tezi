"""1.7B (ve büyük ölçek) için hızlandırılmış LoRA SFT: Qwen3 + C5 karışımı.

`scripts/egitim.py` C4 ve C5 0,6B doğrulama özetlerini korumak için değiştirilmez.
Bu betik aynı bilimsel hiperparametreleri (etkin yığın 16, r=16, alpha=32, lr=2e-4, kosinüs,
yalnız asistan + `egitim_disi` maskesi, `SeyrekKayip`) koruyarak L4/A100 üzerinde:
- `bf16` (Ampere/Ada+) + TF32 + PyTorch SDPA + `adamw_torch_fused`
- GPU'ya uyarlanmış mikro yığın (`yigin * biriktir == 16`)
- İsteğe bağlı `--grad-ckpt-kapali` ve 2 dakikalık en-uzun-dizi hız/VRAM duman testi (`--duman-hiz`)
sunar.
"""
import argparse
import importlib
import json
import math
import random
import time
from pathlib import Path


def hassasiyet_sec(istek: str, major: int, bf16_destekli: bool) -> tuple[str, bool]:
    """Turing (T4, sm_75) üzerinde donanımsal fp16, Ampere+ (sm_80+) üzerinde bf16+tf32 seçer."""
    ampere_ustu = major >= 8
    if istek == "oto":
        hassasiyet = "bf16" if (ampere_ustu and bf16_destekli) else "fp16"
    else:
        hassasiyet = istek
    if hassasiyet == "bf16" and not bf16_destekli:
        raise RuntimeError("GPU bf16 desteklemiyor")
    tf32 = bool(hassasiyet == "bf16" and ampere_ustu)
    return hassasiyet, tf32


def gpu_ayari(gpu_adi: str) -> dict:
    """Etkin yığın 16'yı koruyarak GPU'ya göre güvenli başlangıç ayarını döndürür."""
    ad = (gpu_adi or "").upper()
    if "A100" in ad or "H100" in ad:
        return {"yigin": 4, "biriktir": 4, "hassasiyet": "bf16", "grad_ckpt": True}
    if "L4" in ad or "A10" in ad:
        return {"yigin": 2, "biriktir": 8, "hassasiyet": "bf16", "grad_ckpt": True}
    return {"yigin": 1, "biriktir": 16, "hassasiyet": "fp16", "grad_ckpt": True}


def _kodla(ornek, tok, azami):
    """Şablonla metne çevir, asistan sıralarını etiketle. Uzunsa None (atlanır)."""
    metin = tok.apply_chat_template(ornek["messages"], tools=ornek.get("tools") or None, tokenize=False)
    ids = tok(metin, add_special_tokens=False)["input_ids"]
    if len(ids) > azami:
        return None
    bas = tok("<|im_start|>assistant\n", add_special_tokens=False)["input_ids"]
    son = tok.convert_tokens_to_ids("<|im_end|>")
    ogren = [not m.get("egitim_disi") for m in ornek["messages"] if m["role"] == "assistant"]
    etiket = [-100] * len(ids)
    i, blok = 0, 0
    while i < len(ids):
        if ids[i:i + len(bas)] == bas:
            j = i + len(bas)
            yaz = ogren[blok] if blok < len(ogren) else True
            while j < len(ids) and ids[j] != son:
                if yaz:
                    etiket[j] = ids[j]
                j += 1
            if j < len(ids) and yaz:
                etiket[j] = ids[j]
            i, blok = j, blok + 1
        i += 1
    return {"input_ids": ids, "labels": etiket}


def _duman_altkume(veri: list[dict], yigin: int, biriktir: int, adim: int = 12) -> list[dict]:
    """İlk adımda en uzun dizileri (tepe VRAM sınaması), ardından rastgele örnekleri koyar."""
    etkin = yigin * biriktir
    gerekli = max(etkin * adim, etkin * 2)
    sirali = sorted(range(len(veri)), key=lambda i: len(veri[i]["input_ids"]), reverse=True)
    en_uzun = [veri[i] for i in sirali[:etkin]]
    kalan = [veri[i] for i in sirali[etkin:]]
    rng = random.Random(0)
    rng.shuffle(kalan)
    return (en_uzun + kalan)[:gerekli]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--model", default="Qwen/Qwen3-1.7B")
    p.add_argument("--veri", required=True)
    p.add_argument("--cikti", required=True)
    p.add_argument("--azami-uzunluk", type=int, default=6144)
    p.add_argument("--tur", type=float, default=1.0)
    p.add_argument("--azami-adim", type=int, default=-1)
    p.add_argument("--lr", type=float, default=2e-4)
    p.add_argument("--r", type=int, default=16)
    p.add_argument("--yigin", type=int, default=0, help="0 ise GPU'ya göre otomatik")
    p.add_argument("--biriktir", type=int, default=0, help="0 ise 16 // yigin")
    p.add_argument("--serbest-yigin", action="store_true", help="yigin*biriktir==16 denetimini kaldır")
    p.add_argument("--hassasiyet", choices=("oto", "bf16", "fp16"), default="oto")
    p.add_argument("--grad-ckpt-kapali", action="store_true", help="Gradient checkpointing kapat (VRAM yeterliyse)")
    p.add_argument("--kayit-adim", type=int, default=100)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--arsiv-modul", default="", help="Doğrulanabilir kayıt yayını yapan modül adı (örn. c5_17b)")
    p.add_argument("--duman-hiz", action="store_true", help="En uzun diziler + 10 adımla hız/VRAM sınaması yap")
    a = p.parse_args()

    import torch
    from peft import LoraConfig, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer, Trainer, TrainerCallback, TrainingArguments
    from transformers.trainer_utils import get_last_checkpoint

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU gerekli")
    gpu_adi = torch.cuda.get_device_name(0)
    onerilen = gpu_ayari(gpu_adi)
    yigin = a.yigin or onerilen["yigin"]
    biriktir = a.biriktir or max(1, 16 // yigin)
    if not a.serbest_yigin and yigin * biriktir != 16:
        raise ValueError(f"Etkin yığın 16 olmalı (yigin={yigin}, biriktir={biriktir})")

    major, _ = torch.cuda.get_device_capability(0)
    hassasiyet, tf32 = hassasiyet_sec(a.hassasiyet, major, torch.cuda.is_bf16_supported())
    bf16 = hassasiyet == "bf16"
    grad_ckpt = not a.grad_ckpt_kapali
    if tf32:
        torch.backends.cuda.matmul.allow_tf32 = True
        torch.backends.cudnn.allow_tf32 = True

    yayinla = None
    if a.arsiv_modul and not a.duman_hiz:
        yayinla = importlib.import_module(a.arsiv_modul).yayinla
        torch.manual_seed(a.seed)

    tok = AutoTokenizer.from_pretrained(a.model)
    satirlar = [json.loads(s) for s in open(a.veri, encoding="utf-8")]
    random.Random(a.seed).shuffle(satirlar)
    veri, atlanan = [], 0
    for o in satirlar:
        k = _kodla(o, tok, a.azami_uzunluk)
        if k is None:
            atlanan += 1
        else:
            veri.append(k)
    toplam_token = sum(len(x["input_ids"]) for x in veri)
    ort_token = toplam_token / max(1, len(veri))
    print(f"örnek {len(veri)} (uzun diye atlanan {atlanan}) · token {toplam_token:,} · ort {ort_token:.0f} · "
          f"gpu={gpu_adi} · {hassasiyet} · yigin={yigin}x{biriktir} · grad_ckpt={grad_ckpt}", flush=True)

    egitim_verisi = _duman_altkume(veri, yigin, biriktir, adim=12) if a.duman_hiz else veri
    azami_adim = 12 if a.duman_hiz else a.azami_adim

    dtype = torch.bfloat16 if bf16 else torch.float16
    model = AutoModelForCausalLM.from_pretrained(
        a.model, dtype=dtype, attn_implementation="sdpa", device_map={"": 0},
    )
    model.config.use_cache = False
    if grad_ckpt:
        model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    model = get_peft_model(model, LoraConfig(
        r=a.r, lora_alpha=2 * a.r, lora_dropout=0.05, task_type="CAUSAL_LM",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    ))
    model.print_trainable_parameters()

    def harmanla(parti):
        n = max(len(x["input_ids"]) for x in parti)
        dolgu = tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id
        return {
            "input_ids": torch.tensor([x["input_ids"] + [dolgu] * (n - len(x["input_ids"])) for x in parti]),
            "labels": torch.tensor([x["labels"] + [-100] * (n - len(x["labels"])) for x in parti]),
            "attention_mask": torch.tensor([[1] * len(x["input_ids"]) + [0] * (n - len(x["input_ids"]))
                                            for x in parti]),
        }

    class SeyrekKayip(Trainer):
        """Logit yalnız etiketli tokeni tahmin eden konumlarda hesaplanır (logits_to_keep)."""

        def compute_loss(self, model, inputs, return_outputs=False, num_items_in_batch=None):
            etiket = inputs["labels"]
            hedef_var = (etiket[:, 1:] != -100).any(0)
            konum = hedef_var.nonzero().reshape(-1)
            cikti = model(input_ids=inputs["input_ids"], attention_mask=inputs["attention_mask"],
                          logits_to_keep=konum)
            logit = cikti.logits.float()
            hedef = etiket[:, konum + 1]
            kayip = torch.nn.functional.cross_entropy(
                logit.reshape(-1, logit.size(-1)), hedef.reshape(-1),
                ignore_index=-100, reduction="sum",
            )
            n = num_items_in_batch if num_items_in_batch is not None else (hedef != -100).sum()
            kayip = kayip / n
            return (kayip, cikti) if return_outputs else kayip

    olculen = {"tok_sn": 0.0, "tepe_gb": 0.0}

    class Hiz(TrainerCallback):
        def __init__(self):
            self.t0, self.adim0 = None, 0

        def on_step_end(self, args, state, control, **kw):
            if yayinla and state.global_step == 10:
                control.should_save = True
            if self.t0 is None and state.global_step >= 2:
                self.t0, self.adim0 = time.time(), state.global_step
                return
            if self.t0 is not None and (state.global_step % 10 == 0 or state.global_step == state.max_steps):
                gecen = max(1e-6, time.time() - self.t0)
                adim_token = ort_token * args.per_device_train_batch_size * args.gradient_accumulation_steps
                hiz = (state.global_step - self.adim0) * adim_token / gecen
                tepe = torch.cuda.max_memory_allocated() / 2**30
                olculen["tok_sn"], olculen["tepe_gb"] = hiz, tepe
                tam_adim = math.ceil(len(veri) / (yigin * biriktir))
                kalan = max(0, state.max_steps - state.global_step) * adim_token / max(1.0, hiz)
                tahmini_tam = tam_adim * adim_token / max(1.0, hiz) / 3600
                print(f"[hız] adım {state.global_step}/{state.max_steps} · ~{hiz:,.0f} token/sn · "
                      f"kalan ~{kalan / 3600:.2f} sa · tam tur ~{tahmini_tam:.2f} sa · "
                      f"tepe bellek {tepe:.2f} GB", flush=True)

        def on_train_begin(self, args, state, control, **kw):
            if yayinla or a.duman_hiz:
                print("17B başlangıç", state.global_step, state.max_steps,
                      kw["optimizer"].param_groups[0]["lr"], hassasiyet, flush=True)

        def on_save(self, args, state, control, **kw):
            if yayinla:
                yayinla(Path(args.output_dir) / f"checkpoint-{state.global_step}", hassasiyet=hassasiyet)

    Path(a.cikti).mkdir(parents=True, exist_ok=True)
    arg = TrainingArguments(
        output_dir=a.cikti, num_train_epochs=a.tur, max_steps=azami_adim, learning_rate=a.lr,
        per_device_train_batch_size=yigin, gradient_accumulation_steps=biriktir, warmup_steps=0.03,
        lr_scheduler_type="cosine", logging_steps=10 if not a.duman_hiz else 2,
        save_steps=a.kayit_adim, save_strategy="no" if a.duman_hiz else "steps", save_total_limit=2,
        bf16=bf16, fp16=not bf16, tf32=tf32,
        optim="adamw_torch_fused" if bf16 else "adamw_torch",
        gradient_checkpointing=grad_ckpt,
        gradient_checkpointing_kwargs={"use_reentrant": False} if grad_ckpt else None,
        train_sampling_strategy="sequential" if a.duman_hiz else "group_by_length",
        report_to=[], seed=a.seed, dataloader_pin_memory=True, dataloader_num_workers=0,
    )
    egitici = SeyrekKayip(model=model, args=arg, train_dataset=egitim_verisi,
                          data_collator=harmanla, callbacks=[Hiz()])
    son = None if a.duman_hiz else get_last_checkpoint(a.cikti)
    if son:
        print(f"kaldığı yerden: {son}", flush=True)
    egitici.train(resume_from_checkpoint=son)

    if a.duman_hiz:
        tam_saat = toplam_token / max(1.0, olculen["tok_sn"]) / 3600
        ozet = {
            "gpu": gpu_adi, "hassasiyet": hassasiyet, "yigin": yigin, "biriktir": biriktir,
            "grad_ckpt": grad_ckpt, "tok_sn": round(olculen["tok_sn"], 1),
            "tepe_gb": round(olculen["tepe_gb"], 2), "tahmini_tam_saat": round(tam_saat, 2),
        }
        print("HIZ_DUMAN", json.dumps(ozet, ensure_ascii=False), flush=True)
        return

    model.save_pretrained(Path(a.cikti) / "adaptor")
    tok.save_pretrained(Path(a.cikti) / "adaptor")
    adim = egitici.state.global_step
    if yayinla:
        if adim != egitici.state.max_steps:
            raise RuntimeError("Eğitim erken durdu")
        yayinla(Path(a.cikti) / "adaptor", hassasiyet=hassasiyet)
    print(f"bitti: {adim} adım · adaptör {Path(a.cikti) / 'adaptor'} · "
          f"{math.ceil(len(veri) / (yigin * biriktir))} adım/tur", flush=True)


if __name__ == "__main__":
    main()
