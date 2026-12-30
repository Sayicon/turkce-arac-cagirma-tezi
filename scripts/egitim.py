"""LoRA / QLoRA SFT: Qwen3 + karışım (scripts/karisim.py çıktısı, SFT biçimi: messages + tools).

Kayıp yalnız asistan sıralarında (düşünce, metin, araç çağrısı); sistem, kullanıcı ve araç sonucu maskelenir.
Qwen3 şablonu önceki turların düşüncesini atar; maske şablonun ürettiği metin üzerinden kurulduğu için tutarlı.
Kontrol noktası --kayit-adim'da bir yazılır; aynı --cikti ile yeniden çalıştırınca kaldığı yerden devam eder
(uyku, güncelleme, Kaggle/Colab oturum kopması). Aynı betik yerelde ve Kaggle'da çalışır.

Yerel (RTX 3050 4 GB), önce hız denemesi:
  .venv-egitim/Scripts/python scripts/egitim.py --model Qwen/Qwen3-0.6B --veri data/bulk/karisim_c_sft.jsonl \
      --cikti checkpoints/hiz_06b --qlora --azami-adim 30
"""
import argparse
import json
import math
import random
import time
from pathlib import Path


def _kodla(ornek, tok, azami):
    """Şablonla metne çevir, asistan sıralarını etiketle. Uzunsa None (atlanır; kesmek yarım çağrı öğretir)."""
    metin = tok.apply_chat_template(ornek["messages"], tools=ornek.get("tools") or None, tokenize=False)
    ids = tok(metin, add_special_tokens=False)["input_ids"]
    if len(ids) > azami:
        return None
    bas = tok("<|im_start|>assistant\n", add_special_tokens=False)["input_ids"]
    son = tok.convert_tokens_to_ids("<|im_end|>")
    # Asistan blokları mesajlarla sırayla eşleşir; `egitim_disi` (v4_duzelt'in kasıtlı hatalı çağrısı) öğrenilmez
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
                etiket[j] = ids[j]  # <|im_end|> da öğrenilsin (durmayı bilmek)
            i, blok = j, blok + 1
        i += 1
    return {"input_ids": ids, "labels": etiket}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--model", default="Qwen/Qwen3-0.6B")
    p.add_argument("--veri", required=True)
    p.add_argument("--cikti", required=True)
    p.add_argument("--azami-uzunluk", type=int, default=2048)
    p.add_argument("--tur", type=float, default=1.0, help="epoch")
    p.add_argument("--azami-adim", type=int, default=-1, help="hız denemesi için")
    p.add_argument("--lr", type=float, default=2e-4)
    p.add_argument("--r", type=int, default=16)
    p.add_argument("--yigin", type=int, default=1)
    p.add_argument("--biriktir", type=int, default=16, help="gradient accumulation")
    p.add_argument("--kayit-adim", type=int, default=100)
    p.add_argument("--qlora", action="store_true", help="4-bit taban (4 GB kart için)")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--c4-arsiv", action="store_true", help="Colab C4 için doğrulanabilir kayıt üret")
    a = p.parse_args()

    import torch
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    from transformers import (AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig, Trainer, TrainerCallback,
                              TrainingArguments)
    from transformers.trainer_utils import get_last_checkpoint
    if a.c4_arsiv:
        from c4 import yayinla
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
    print(f"örnek {len(veri)} (uzun diye atlanan {atlanan}) · token {toplam_token:,} · "
          f"ort {toplam_token / max(1, len(veri)):.0f}", flush=True)

    nicem = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True,
                               bnb_4bit_compute_dtype=torch.float16) if a.qlora else None
    model = AutoModelForCausalLM.from_pretrained(a.model, quantization_config=nicem, torch_dtype=torch.float16,
                                                 device_map={"": 0})
    model.config.use_cache = False
    if a.qlora:
        model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    else:
        model.gradient_checkpointing_enable()
    model = get_peft_model(model, LoraConfig(r=a.r, lora_alpha=2 * a.r, lora_dropout=0.05, task_type="CAUSAL_LM",
                                             target_modules=["q_proj", "k_proj", "v_proj", "o_proj",
                                                             "gate_proj", "up_proj", "down_proj"]))
    model.print_trainable_parameters()

    def harmanla(parti):
        n = max(len(x["input_ids"]) for x in parti)
        dolgu = tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id
        return {"input_ids": torch.tensor([x["input_ids"] + [dolgu] * (n - len(x["input_ids"])) for x in parti]),
                "labels": torch.tensor([x["labels"] + [-100] * (n - len(x["labels"])) for x in parti]),
                "attention_mask": torch.tensor([[1] * len(x["input_ids"]) + [0] * (n - len(x["input_ids"]))
                                                for x in parti])}

    class SeyrekKayip(Trainer):
        """Logit yalnız etiketli tokeni tahmin eden konumlarda hesaplanır (logits_to_keep).
        152K sözlükte tam logit dizi başına >1 GB; asistan payı ~%10 olduğundan bellek ve süre düşer, kayıp aynı."""

        def compute_loss(self, model, inputs, return_outputs=False, num_items_in_batch=None):
            etiket = inputs["labels"]
            hedef_var = (etiket[:, 1:] != -100).any(0)
            konum = hedef_var.nonzero().squeeze(-1)  # konum p, p+1'deki etiketi tahmin eder
            cikti = model(input_ids=inputs["input_ids"], attention_mask=inputs["attention_mask"],
                          logits_to_keep=konum)
            logit = cikti.logits.float()
            hedef = etiket[:, konum + 1]
            kayip = torch.nn.functional.cross_entropy(logit.reshape(-1, logit.size(-1)), hedef.reshape(-1),
                                                      ignore_index=-100, reduction="sum")
            n = num_items_in_batch if num_items_in_batch is not None else (hedef != -100).sum()
            kayip = kayip / n
            return (kayip, cikti) if return_outputs else kayip

    class Hiz(TrainerCallback):  # saniyede işlenen token: süre tahmini ve yerel/Kaggle kararı için
        def __init__(self):
            self.t0, self.adim0 = None, 0

        def on_step_end(self, args, state, control, **kw):
            if a.c4_arsiv and state.global_step == 10:
                control.should_save = True
            if self.t0 is None:
                self.t0, self.adim0 = time.time(), state.global_step
                return
            if state.global_step % 10 == 0:
                gecen = time.time() - self.t0
                ort = toplam_token / len(veri) * args.per_device_train_batch_size * args.gradient_accumulation_steps
                hiz = (state.global_step - self.adim0) * ort / gecen
                kalan = (state.max_steps - state.global_step) * ort / hiz
                print(f"[hız] adım {state.global_step}/{state.max_steps} · ~{hiz:,.0f} token/sn · "
                      f"kalan ~{kalan / 3600:.1f} sa · tepe bellek {torch.cuda.max_memory_allocated() / 2**30:.2f} GB",
                      flush=True)

        def on_train_begin(self, args, state, control, **kw):
            if a.c4_arsiv:
                print("C4 başlangıç", state.global_step, state.max_steps,
                      kw["optimizer"].param_groups[0]["lr"], flush=True)

        def on_save(self, args, state, control, **kw):
            if a.c4_arsiv:
                yayinla(Path(args.output_dir) / f"checkpoint-{state.global_step}")

    Path(a.cikti).mkdir(parents=True, exist_ok=True)
    arg = TrainingArguments(
        output_dir=a.cikti, num_train_epochs=a.tur, max_steps=a.azami_adim, learning_rate=a.lr,
        per_device_train_batch_size=a.yigin, gradient_accumulation_steps=a.biriktir, warmup_steps=0.03,  # transformers 5: <1 ise oran
        lr_scheduler_type="cosine", logging_steps=10, save_steps=a.kayit_adim, save_total_limit=2,
        fp16=True, optim="paged_adamw_8bit" if a.qlora else "adamw_torch", gradient_checkpointing=True,
        train_sampling_strategy="group_by_length", report_to=[], seed=a.seed, dataloader_pin_memory=False)
    egitici = SeyrekKayip(model=model, args=arg, train_dataset=veri, data_collator=harmanla, callbacks=[Hiz()])
    son = get_last_checkpoint(a.cikti)
    if son:
        print(f"kaldığı yerden: {son}", flush=True)
    egitici.train(resume_from_checkpoint=son)
    model.save_pretrained(Path(a.cikti) / "adaptor")
    tok.save_pretrained(Path(a.cikti) / "adaptor")
    adim = egitici.state.global_step
    if a.c4_arsiv:
        if adim != egitici.state.max_steps:
            raise RuntimeError("Eğitim erken durdu")
        yayinla(Path(a.cikti) / "adaptor")
    print(f"bitti: {adim} adım · adaptör {Path(a.cikti) / 'adaptor'} · "
          f"{math.ceil(len(veri) / (a.yigin * a.biriktir))} adım/tur", flush=True)


if __name__ == "__main__":
    main()
