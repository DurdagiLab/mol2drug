#!/usr/bin/env python3
"""Measure whether engine agreement actually separates correct readings from wrong ones.

    python tools/measure_consensus.py                      # 16 reference drugs, rendered and read back
    python tools/measure_consensus.py --images paper_images/   # real figures, no ground truth
    python tools/measure_consensus.py --truth truth.csv --images figs/   # your own labelled set
    python tools/measure_consensus.py --out docs/OCSR-CONSENSUS.md

Why this script exists
----------------------
A confidence signal that has not been measured is decoration. MolScribe's own score looked
usable on clean renders and ran backwards on real journal figures, and the only reason we know
that is that somebody checked. Agreement between engines replaces that score, so it gets the same
treatment: it is measured against readings whose correct answer is known, and the numbers are
written down with the sample size next to them.

What it can and cannot establish
--------------------------------
With ground truth (the `--truth` path, and the built-in set of 16 drugs) this measures how often
the shown reading was right at each agreement tier. That is the number that says whether the tier
means anything.

The built-in set is RENDERED BY RDKit. Clean renders are much easier than literature: the
published state of the art on real figures is around 41 % exact match, and this pipeline scored
14/16 on clean renders (2026-12-03, both engines) while misreading figures from actual papers. So
a high number here is necessary, not sufficient, and must never be quoted as accuracy on
literature.

Without ground truth (`--images` alone) nothing is scored. The tiers are counted and every
reading is printed so a chemist can check them by eye. A tier distribution is not an accuracy.

It talks to the OCSR service directly rather than through the API: the per-engine readings and
the vote live there in full, and the quota and chemistry layers add nothing to this measurement.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any, Optional

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate_chemistry import DRUGS, render_png  # noqa: E402  (shared reference set and renderer)

DEFAULT_URL = os.getenv("OCSR_SERVICE_URL", "http://127.0.0.1:9000/ocsr")
TIERS = ("agreed", "skeleton_only", "disagreed", "single", "none")


def inchikey(smiles: str) -> Optional[str]:
    from rdkit import Chem, RDLogger
    from rdkit.Chem import inchi as rd_inchi

    RDLogger.DisableLog("rdApp.error")
    mol = Chem.MolFromSmiles(smiles or "")
    if mol is None:
        return None
    return rd_inchi.MolToInchiKey(mol) or None


def read_image(url: str, png: bytes, name: str, mode: str, timeout: float) -> dict[str, Any]:
    t0 = time.monotonic()
    r = httpx.post(url, files={"file": (name, png, "image/png")}, data={"mode": mode},
                   timeout=timeout)
    r.raise_for_status()
    out = r.json()
    out["_seconds"] = round(time.monotonic() - t0, 2)
    return out


def verdict(reading_key: Optional[str], truth_key: Optional[str]) -> Optional[str]:
    """exact / skeleton / wrong, or None when there is nothing to compare against."""
    if truth_key is None or reading_key is None:
        return None
    if reading_key == truth_key:
        return "exact"
    return "skeleton" if reading_key.split("-")[0] == truth_key.split("-")[0] else "wrong"


def measure(url: str, items: list[tuple[str, bytes, Optional[str]]], mode: str,
            timeout: float) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for name, png, truth in items:
        truth_key = inchikey(truth) if truth else None
        try:
            payload = read_image(url, png, f"{name}.png", mode, timeout)
        except Exception as exc:
            print(f"  {name}: FAILED ({type(exc).__name__}: {exc})", file=sys.stderr)
            continue

        agreement = payload.get("agreement") or {}
        shown = payload.get("engine")
        per_engine = {}
        for r in payload.get("readings") or []:
            key = r.get("inchikey") or inchikey(r.get("smiles", ""))
            per_engine[r["engine"]] = {
                "smiles": r.get("smiles", ""),
                "valid": r.get("valid", False),
                "reason": r.get("reason"),
                "confidence": r.get("confidence"),
                "inchikey": key,
                "verdict": verdict(key, truth_key),
            }

        shown_key = payload.get("inchikey") or inchikey(payload.get("smiles", ""))
        rows.append({
            "name": name,
            "truth": truth,
            "truth_inchikey": truth_key,
            "tier": agreement.get("tier"),
            "engines_ran": agreement.get("engines_ran") or [],
            "shown_engine": shown,
            "shown_smiles": payload.get("smiles", ""),
            "shown_verdict": verdict(shown_key, truth_key),
            "model_score": payload.get("confidence"),
            "seconds": payload.get("_seconds"),
            "engines": per_engine,
            "warnings": payload.get("warnings") or [],
        })
        tier = agreement.get("tier")
        v = rows[-1]["shown_verdict"]
        print(f"  {name:22s} {str(tier):14s} {v or '(no ground truth)'}  {rows[-1]['seconds']}s")
    return rows


# --- reporting -------------------------------------------------------------------------------

def table(headers: list[str], body: list[list[str]]) -> str:
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join("---" for _ in headers) + "|"]
    out += ["| " + " | ".join(r) + " |" for r in body]
    return "\n".join(out)


def tier_vs_correct(rows: list[dict[str, Any]]) -> str:
    """The number this whole exercise is for: at each tier, was the shown reading right?"""
    scored = [r for r in rows if r["shown_verdict"] is not None]
    if not scored:
        return "_No ground truth in this run, so nothing is scored._"
    body = []
    for tier in TIERS:
        at = [r for r in scored if r["tier"] == tier]
        if not at:
            continue
        exact = sum(1 for r in at if r["shown_verdict"] == "exact")
        skel = sum(1 for r in at if r["shown_verdict"] == "skeleton")
        body.append([tier, str(len(at)), f"{exact}/{len(at)}", str(skel)])
    return table(["Agreement", "n", "Shown reading exactly right", "Right skeleton, wrong stereo"],
                 body)


def per_engine_accuracy(rows: list[dict[str, Any]]) -> str:
    scored = [r for r in rows if r["truth_inchikey"]]
    if not scored:
        return "_No ground truth in this run._"
    engines = sorted({e for r in scored for e in r["engines"]})
    body = []
    for e in engines:
        seen = [r["engines"][e] for r in scored if e in r["engines"]]
        exact = sum(1 for s in seen if s["verdict"] == "exact")
        body.append([e, f"{exact}/{len(seen)}"])
    either = sum(1 for r in scored
                 if any(s["verdict"] == "exact" for s in r["engines"].values()))
    both = sum(1 for r in scored
               if r["engines"] and all(s["verdict"] == "exact" for s in r["engines"].values()))
    body.append(["at least one engine", f"{either}/{len(scored)}"])
    body.append(["every engine", f"{both}/{len(scored)}"])
    return table(["Engine", "Exactly right"], body)


def score_comparison(rows: list[dict[str, Any]]) -> str:
    """What the discarded confidence score would have said, kept alongside for comparison."""
    scored = [r for r in rows if r["shown_verdict"] is not None and r["model_score"] is not None]
    if not scored:
        return "_No model score was reported, or there is no ground truth to compare it with._"
    right = [r["model_score"] for r in scored if r["shown_verdict"] == "exact"]
    wrong = [r["model_score"] for r in scored if r["shown_verdict"] != "exact"]
    fmt = lambda xs: (f"{min(xs):.3f}-{max(xs):.3f}" if len(xs) > 1  # noqa: E731
                      else f"{xs[0]:.3f}") if xs else "-"
    return table(["Shown reading", "n", "Model score range"],
                 [["exactly right", str(len(right)), fmt(right)],
                  ["not exactly right", str(len(wrong)), fmt(wrong)]])


def readings_listing(rows: list[dict[str, Any]]) -> str:
    out = []
    for r in rows:
        out.append(f"**{r['name']}** — {r['tier']}")
        if r["truth"]:
            out.append(f"- ground truth: `{r['truth']}`")
        for engine, s in r["engines"].items():
            mark = {"exact": "correct", "skeleton": "stereochemistry wrong",
                    "wrong": "wrong"}.get(s["verdict"] or "", "unverified")
            score = f", score {s['confidence']:.3f}" if s["confidence"] is not None else ""
            bad = "" if s["valid"] else f" [excluded: {s['reason']}]"
            out.append(f"- {engine}: `{s['smiles']}` — {mark}{score}{bad}")
        out.append("")
    return "\n".join(out)


def report(rows: list[dict[str, Any]], label: str, url: str) -> str:
    counts = Counter(r["tier"] for r in rows)
    times = [r["seconds"] for r in rows if r["seconds"]]
    engines = sorted({e for r in rows for e in r["engines"]})
    return f"""## {label}

Measured {time.strftime('%Y-%m-%d')} against `{url}`.
n = {len(rows)} images. Engines ({len(engines)}, run one after the other):
{', '.join(engines) or 'none'}.
Median time per image: {sorted(times)[len(times) // 2] if times else '-'} s.

### Did agreement predict a correct reading?

{tier_vs_correct(rows)}

### Each engine on its own

{per_engine_accuracy(rows)}

### What the model's own score would have said

{score_comparison(rows)}

### Tier distribution

{table(['Agreement', 'n'], [[t, str(counts[t])] for t in TIERS if counts[t]])}

### Every reading

{readings_listing(rows)}"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default=DEFAULT_URL, help=f"OCSR service endpoint (default {DEFAULT_URL})")
    ap.add_argument("--images", type=Path, help="folder of images to read instead of the built-in set")
    ap.add_argument("--truth", type=Path, help="CSV with columns filename,smiles for --images")
    ap.add_argument("--mode", default="paper", choices=["paper", "hand_drawn"])
    ap.add_argument("--timeout", type=float, default=300.0)
    ap.add_argument("--out", type=Path, help="write the report here instead of stdout")
    ap.add_argument("--json", type=Path, help="also dump the raw rows as JSON")
    args = ap.parse_args()

    if args.images:
        truth: dict[str, str] = {}
        if args.truth:
            with args.truth.open(newline="") as fh:
                for row in csv.DictReader(fh):
                    truth[row["filename"].strip()] = row["smiles"].strip()
        files = sorted(p for p in args.images.iterdir()
                       if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"})
        if not files:
            print(f"No images in {args.images}", file=sys.stderr)
            return 2
        items = [(p.name, p.read_bytes(), truth.get(p.name)) for p in files]
        label = f"Real images — `{args.images}`"
        if not truth:
            label += " (no ground truth: nothing is scored)"
    else:
        print("Rendering the reference set...", file=sys.stderr)
        items = [(name, render_png(smiles), smiles) for name, smiles in DRUGS.items()]
        label = "Clean RDKit renders (not literature)"

    print(f"Reading {len(items)} images via {args.url}", file=sys.stderr)
    rows = measure(args.url, items, args.mode, args.timeout)
    if not rows:
        print("Nothing was read; is the OCSR service running?", file=sys.stderr)
        return 1

    text = report(rows, label, args.url)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n")
        print(f"Wrote {args.out}", file=sys.stderr)
    else:
        print(text)
    if args.json:
        args.json.write_text(json.dumps(rows, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
