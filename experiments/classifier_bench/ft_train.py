#!/usr/bin/env python3
"""Phase 1.5 LoRA fine-tuning of a sentence encoder with a multi-label head (runs on the local GPU workstation).

For each (loss, variant) it trains one model per repo-grouped fold (fold f held out) plus one "full"
model on all train rows, and stores sigmoid probabilities at a few epochs:
  fold f   -> out-of-fold probabilities for every row of fold f (tune thresholds and the names gate on these)
  full     -> probabilities for both held-out splits (scored once, after every choice is made)

Variants:
  alone  head on the fine-tuned self embedding only
  graph  head on [fine-tuned self embedding, struct, names scores, frozen imported/importer neighbour means, counts]
         (the arm3b feature set, with the self embedding trainable)

Losses: bce_w (BCE, pos_weight = clamp(sqrt(neg/pos), 1, 10)), focal (gamma 2), asl (gamma+ 1, gamma- 4, clip 0.05).
Silver rows weigh --w-sil (0.15, the S6 weight). Nothing here reads the held-out labels.

  python ft_train.py --pack-dir DIR --model nomic-ai/CodeRankEmbed --tag coderank --losses bce_w,focal,asl \
      --variants alone,graph --out OUT
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

SIDE_SCALE_EMB = 8.0
EMB_SCALE = 8.0
N_STRUCT, N_NAMES = 57, 59


def bce_w(z, y, w, pos_weight):
    return (F.binary_cross_entropy_with_logits(z, y, pos_weight=pos_weight, reduction="none") * w[:, None]).sum() / w.sum()


def focal(z, y, w, pos_weight, gamma=2.0):
    p = torch.sigmoid(z)
    ce = F.binary_cross_entropy_with_logits(z, y, reduction="none")
    pt = p * y + (1 - p) * (1 - y)
    return (ce * (1 - pt) ** gamma * w[:, None]).sum() / w.sum()


def asl(z, y, w, pos_weight, g_pos=1.0, g_neg=4.0, clip=0.05, eps=1e-8):
    p = torch.sigmoid(z)
    pm = (p - clip).clamp(min=0) if clip else p
    lp = y * torch.log(p.clamp(min=eps)) * (1 - p) ** g_pos
    ln = (1 - y) * torch.log((1 - pm).clamp(min=eps)) * pm ** g_neg
    return -((lp + ln) * w[:, None]).sum() / w.sum()


LOSSES = {"bce_w": bce_w, "focal": focal, "asl": asl}


class Net(nn.Module):
    def __init__(self, enc, pooling_cls: bool, d_in: int, n_out: int, bias: torch.Tensor, dropout=0.1):
        super().__init__()
        self.enc, self.cls = enc, pooling_cls
        self.head = nn.Sequential(nn.Dropout(dropout), nn.Linear(d_in, n_out))
        nn.init.normal_(self.head[1].weight, std=0.01)
        self.head[1].bias.data.copy_(bias)

    def embed(self, ids, mask):
        h = self.enc(input_ids=ids, attention_mask=mask)[0].float()
        if self.cls:
            e = h[:, 0]
        else:
            m = mask[:, :, None].float()
            e = (h * m).sum(1) / m.sum(1).clamp(min=1)
        return F.normalize(e, dim=-1)

    def forward(self, ids, mask, side=None):
        e = self.embed(ids, mask) * EMB_SCALE
        x = e if side is None else torch.cat([e, side], 1)
        return self.head(x), e


def side_features(S: np.ndarray) -> np.ndarray:
    """Scale the stored side block: struct and names as stored, neighbour means x8, counts as stored."""
    S = S.copy()
    a = N_STRUCT + N_NAMES
    d = (S.shape[1] - a - 2) // 2
    S[:, a:a + 2 * d] *= SIDE_SCALE_EMB
    return S


def pad(batch_ids, dev):
    L = max(len(x) for x in batch_ids)
    ids = torch.zeros(len(batch_ids), L, dtype=torch.long)
    mask = torch.zeros(len(batch_ids), L, dtype=torch.long)
    for i, x in enumerate(batch_ids):
        ids[i, :len(x)] = torch.tensor(x)
        mask[i, :len(x)] = 1
    return ids.to(dev), mask.to(dev)


@torch.no_grad()
def predict(net, tok_ids, side, dev, bs=64):
    net.eval()
    order = np.argsort([len(x) for x in tok_ids])
    out = np.zeros((len(tok_ids), net.head[1].out_features), dtype=np.float32)
    for s in range(0, len(order), bs):
        idx = order[s:s + bs]
        ids, mask = pad([tok_ids[i] for i in idx], dev)
        sd = None if side is None else torch.from_numpy(side[idx]).to(dev)
        with torch.autocast("cuda", dtype=torch.float16):
            z, _ = net(ids, mask, sd)
        out[idx] = torch.sigmoid(z.float()).cpu().numpy()
    return out


def train_one(a, st_cpu, tok_ids, Y, w, side, tr_idx, evals, loss_name, lora_cfg, seed, dev):
    """train on tr_idx; evals maps epoch -> callable(net) -> dict of arrays. Returns (results, stats)."""
    from peft import LoraConfig, get_peft_model

    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    enc = copy.deepcopy(st_cpu[0].auto_model)
    pooling_cls = bool(st_cpu[1].pooling_mode_cls_token)
    enc = get_peft_model(enc, LoraConfig(r=a.rank, lora_alpha=2 * a.rank, lora_dropout=0.05, target_modules=lora_cfg, bias="none"))
    if a.grad_ckpt:
        enc.base_model.model.gradient_checkpointing_enable()
    enc.to(dev)
    n_cls = Y.shape[1]
    Wt = w[tr_idx]
    pos = (Y[tr_idx] * Wt[:, None]).sum(0)
    tot = Wt.sum()
    prior = np.clip(pos / tot, 1e-3, 0.5)
    pw = np.clip(np.sqrt(np.maximum(tot - pos, 1e-9) / np.maximum(pos, 1e-9)), 1.0, 10.0)
    d_in = a.dim
    if side is not None:
        d_in += side.shape[1]
    net = Net(enc, pooling_cls, d_in, n_cls, torch.tensor(np.log(prior / (1 - prior)), dtype=torch.float32)).to(dev)
    pw_t = torch.tensor(pw, dtype=torch.float32, device=dev)
    lora_params = [p for p in net.enc.parameters() if p.requires_grad]
    opt = torch.optim.AdamW([{"params": lora_params, "lr": a.lr}, {"params": net.head.parameters(), "lr": a.head_lr, "weight_decay": 0.01}], weight_decay=0.0)
    steps_per_epoch = math.ceil(len(tr_idx) / a.batch)
    total = steps_per_epoch * a.epochs
    warm = max(1, int(0.1 * total))
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1.0, (s + 1) / warm) * (0.05 + 0.95 * 0.5 * (1 + math.cos(math.pi * min(1.0, s / total)))))
    scaler = torch.amp.GradScaler("cuda")
    loss_fn = LOSSES[loss_name]
    Yt = torch.from_numpy(Y.astype(np.float32))
    wt = torch.from_numpy(w.astype(np.float32))
    torch.cuda.reset_peak_memory_stats()
    torch.cuda.synchronize()
    t0 = time.perf_counter()
    res, losses = {}, []
    for ep in range(1, a.epochs + 1):
        net.train()
        perm = rng.permutation(tr_idx)
        chunks = [perm[i:i + a.batch * 16] for i in range(0, len(perm), a.batch * 16)]
        batches = []
        for ch in chunks:
            ch = ch[np.argsort([len(tok_ids[i]) for i in ch])]
            batches += [ch[i:i + a.batch] for i in range(0, len(ch), a.batch)]
        rng.shuffle(batches)
        run = 0.0
        for b in batches:
            ids, mask = pad([tok_ids[i] for i in b], dev)
            sd = None if side is None else torch.from_numpy(side[b]).to(dev)
            with torch.autocast("cuda", dtype=torch.float16):
                z, _ = net(ids, mask, sd)
            loss = loss_fn(z.float(), Yt[b].to(dev), wt[b].to(dev), pw_t)
            opt.zero_grad(set_to_none=True)
            scaler.scale(loss).backward()
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            scaler.step(opt)
            scaler.update()
            sched.step()
            run += float(loss) * len(b)
        losses.append(round(run / len(tr_idx), 5))
        if ep in evals:
            torch.cuda.synchronize()
            res[ep] = evals[ep](net)
    torch.cuda.synchronize()
    stats = {"train_s": round(time.perf_counter() - t0, 1), "peak_vram_mib": int(torch.cuda.max_memory_allocated() / 2**20),
             "epoch_loss": losses, "rows": int(len(tr_idx)), "lora_params_m": round(sum(p.numel() for p in lora_params) / 1e6, 2)}
    return res, stats, net


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack-dir", required=True)
    ap.add_argument("--pack-name", default="ft_pack.npz")
    ap.add_argument("--model", default="nomic-ai/CodeRankEmbed")
    ap.add_argument("--tag", default="coderank")
    ap.add_argument("--losses", default="bce_w,focal,asl")
    ap.add_argument("--variants", default="alone,graph")
    ap.add_argument("--folds", default="0,1,2,3,4,full")
    ap.add_argument("--epochs", type=int, default=6)
    ap.add_argument("--eval-epochs", default="2,4,6")
    ap.add_argument("--w-sil", type=float, default=0.15)
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--head-lr", type=float, default=3e-3)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--max-len", type=int, default=512)
    ap.add_argument("--dim", type=int, default=None)
    ap.add_argument("--grad-ckpt", action="store_true")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", required=True)
    ap.add_argument("--save-adapter", action="store_true")
    a = ap.parse_args()
    from sentence_transformers import SentenceTransformer

    dev = "cuda"
    pack = np.load(Path(a.pack_dir) / a.pack_name, allow_pickle=False)
    texts = json.loads((Path(a.pack_dir) / "ft_texts.json").read_text())
    st = SentenceTransformer(a.model, trust_remote_code=True, device="cpu")
    a.dim = st[1].word_embedding_dimension
    tok = st.tokenizer
    enc = lambda T: [x[: a.max_len] for x in tok(T, add_special_tokens=True, truncation=True, max_length=a.max_len)["input_ids"]]  # noqa: E731
    tr_ids, hs_ids, hf_ids = enc(texts["train"]), enc(texts["heldout_structured"]), enc(texts["heldout_flat"])
    Y = pack["Y_train"].astype(np.float32)
    gold = pack["gold"]
    w = np.where(gold, 1.0, a.w_sil).astype(np.float32)
    folds = pack["folds"]
    targets = ["Wqkv", "out_proj", "fc11", "fc12", "fc2"] if a.tag == "coderank" else ["query", "key", "value", "dense"]
    ee = [int(x) for x in a.eval_epochs.split(",")]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    meta_path = out / "run_meta.json"
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
    print("tokens train mean/max", np.mean([len(x) for x in tr_ids]), max(len(x) for x in tr_ids), flush=True)
    for variant in a.variants.split(","):
        side_tr = side_features(pack["side_train"]) if variant == "graph" else None
        side_h = {"heldout_structured": side_features(pack["side_heldout_structured"]) if variant == "graph" else None,
                  "heldout_flat": side_features(pack["side_heldout_flat"]) if variant == "graph" else None}
        for loss_name in a.losses.split(","):
            combo = f"{a.tag}_{loss_name}_{variant}"
            for f in a.folds.split(","):
                fp = out / combo / f"{f}.npz"
                if fp.exists():
                    continue
                fp.parent.mkdir(parents=True, exist_ok=True)
                if f == "full":
                    tr_idx = np.arange(len(tr_ids))
                    evals = {e: (lambda net: {"hs": predict(net, hs_ids, side_h["heldout_structured"], dev),
                                              "hf": predict(net, hf_ids, side_h["heldout_flat"], dev)}) for e in ee}
                else:
                    tr_idx = np.where(folds != int(f))[0]
                    va = np.where(folds == int(f))[0]
                    evals = {e: (lambda net, va=va: {"oof": predict(net, [tr_ids[i] for i in va], None if side_tr is None else side_tr[va], dev), "idx": va}) for e in ee}
                res, stats, net = train_one(a, st, tr_ids, Y, w, side_tr, tr_idx, evals, loss_name, targets, a.seed, dev)
                arrs = {}
                for e, d in res.items():
                    for k, v in d.items():
                        arrs[f"{k}_e{e}"] = v
                np.savez(fp, **arrs)
                if f == "full" and a.save_adapter:
                    net.enc.save_pretrained(str(out / combo / "adapter"))
                    torch.save(net.head.state_dict(), out / combo / "head.pt")
                meta[f"{combo}/{f}"] = stats
                meta_path.write_text(json.dumps(meta, indent=1))
                print(combo, f, stats, flush=True)
                del net
                torch.cuda.empty_cache()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
