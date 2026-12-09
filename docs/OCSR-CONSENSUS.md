---
name: mol2drug-ocsr-consensus
description: Why the model's confidence score was dropped, what replaced it, and what the replacement has actually been measured to do
---

# Reading the drawing, and knowing when not to trust it

Written 2026-12-02.

Everything this app says about a molecule — properties, published rules, structural alerts,
nearest approved drugs, and later target hypotheses and docking — describes **whatever structure
came out of the image**. If that structure is wrong, all of it is wrong, confidently and in
detail. So the reading step is the one place where a confidence signal has to mean something.

## 1. The measurement that forced this

MolScribe reports a confidence score with every reading. It looked usable:

| Clean RDKit renders | Score |
|---|---|
| correct readings | 0.860 – 0.914 |
| incorrect readings | 0.739, 0.036 |

A threshold around 0.8 would have worked on that set. Then the same pipeline was run on
screenshots of figures from real papers:

| Real journal figures | Reading | Score |
|---|---|---|
| figure 1 | **correct** | 0.301 |
| figure 2 | **correct** | 0.386 |
| figure 3 | **wrong** — invented a propane chain that is not in the drawing | 0.579 |

The two lowest scores went to the correct readings and the highest went to the fabrication. A
threshold fitted on clean renders would have rejected both correct readings and passed the
fabrication. **No threshold was set, and the score is not displayed.**

This is not a defect peculiar to MolScribe. A model's own output probability is a statement about
its training distribution, and clean vector renders are not the distribution real figures come
from. The honest conclusion is that a single model cannot tell us when it is wrong.

## 2. What replaced it

Two models that were trained separately read every image, and their **answers** are compared.

- **MolScribe** (Qian et al., *J Chem Inf Model* 2023; MIT) stays the primary reading.
- **MolNexTR** (Chen et al., *J Cheminform* 2024; Apache-2.0) is the second.
- **DECIMER** is the planned third and is the only open model trained on hand-drawn structures,
  which is the one capability this app claims and has never tested. It cannot join this process:
  it pins TensorFlow versions that drag numpy, OpenCV and protobuf backwards and sets
  `CUDA_VISIBLE_DEVICES` at import, so it needs a container of its own.

The published evidence for the approach: inter-engine agreement separates correct from incorrect
OCSR readings far better than any single model's self-assessment. That is the claim being tested
here on our own images, in §4 — it is not taken on trust.

### Why both engines fit in one process

MolNexTR pins exactly the same `timm==0.4.12`, `albumentations==1.1.0` and `OpenNMT-py==2.2.0`
that MolScribe needs. This was checked before any code was written, because a conflict would have
meant a second container and a different plan. Its `install_requires` also names
`pyonmttok==1.37.1` and `pytorch-lightning`; neither is imported on the inference path, so neither
is installed.

MolNexTR's own `MolNexTRSingleton` is bypassed. It performs its own hardware detection and its own
silent CPU fallback, and the device decision belongs to the service, where a fallback is reported
in the response instead of disappearing into a log.

### The comparability gate

A reading only takes part in the comparison if it can be compared at all:

| Rejected | Why |
|---|---|
| does not parse | nothing to compare |
| contains R-groups / attachment points | a legitimate Markush drawing, but two engines placing `*` differently is not a chemical disagreement, and no property can be computed either way |
| fewer than 4 heavy atoms | below this an OCSR output is a scrap from a failed parse, not a molecule. The floor is deliberately low: acetone and acetic acid have four heavy atoms and are real things a paper can show |
| four or more identical fragments | the pattern produced by a photograph of a leaf, which came back as a cloud of identical one-atom fragments. A genuine salt carries one or two counterions |

The last one is our own heuristic from an observed failure, not a published constant, and is
recorded as such. The gate decides whether a reading may **vote**; it is not the app's structure
validity check, which is stricter and separate.

### The tiers

Readings that pass the gate are compared by **stereochemistry-preserving InChIKey**, with the
first block (connectivity alone) compared separately:

| Tier | Meaning |
|---|---|
| `agreed` | every valid reading gave the same structure, stereochemistry included |
| `skeleton_only` | same connectivity, different stereochemistry or protonation |
| `disagreed` | different molecules |
| `single` | only one engine produced a readable structure |
| `none` | none did |

`skeleton_only` exists because it is the most dangerous near-miss this app can produce. Two
enantiomers have identical molecular weight, logP, TPSA, QED, every published rule verdict and
every structural alert. Nothing downstream would show a difference, and the drawing is the only
thing that can settle it.

No probability is produced. There is nothing calibrated to calibrate against, and a number would
be read as one.

### What is deliberately *not* done

- **The shown reading never changes engine on a disagreement.** Swapping in the other answer would
  hide the one thing the user is being asked to look at. The only exception is a reading that
  failed the gate, since an unparsable string is not a structure to show.
- **Agreement is never called proof.** Two engines trained on overlapping synthetic data can make
  the same mistake; correlated errors are expected. The app prints this sentence next to the
  verdict every time it shows one.
- **Nothing is preselected when the engines disagree.** A default would be answered by pressing
  Confirm without looking, which is the failure the Verify screen exists to prevent.
- **Per-atom scores are no longer printed.** They come from the same model whose overall score ran
  backwards, and two decimal places beside an atom read as a calibrated probability. The list is
  ordered least-certain first, so the ranking survives without the number.

## 3. What the user sees

| Situation | Verify screen |
|---|---|
| `agreed` | "Engines agree", green, plus the sentence about evidence versus proof |
| `single` | amber: only one engine could read it, so there is nothing to check it against |
| `skeleton_only` | amber, **both structures drawn side by side**, Confirm disabled until one is chosen |
| `disagreed` | amber, both structures drawn side by side, Confirm disabled until one is chosen |
| `none` | the structure is unusable and the existing invalid-structure path takes over |
| no agreement field | nothing is claimed (a typed SMILES, an older saved record, or a single-engine server) |

Choosing the second engine's reading re-analyses that structure rather than patching the result,
so the properties, rules and alerts always describe the molecule on screen. The record keeps which
engine read it, and the structure keeps the provenance of the image it came from rather than being
recorded as something typed in by hand.

## 4. Measurements

Produced by `tools/measure_consensus.py`, which talks to the OCSR service directly and scores each
reading against a known answer by InChIKey.

```
python tools/measure_consensus.py --out docs/ocsr-consensus-renders.md
python tools/measure_consensus.py --images paper_images/ --out docs/ocsr-consensus-figures.md
```

Two sets, with very different standing:

1. **16 reference drugs, rendered by RDKit.** Ground truth is the SMILES they were drawn from, so
   every reading is scored. These are clean vector renders and are *much* easier than literature:
   the published state of the art on real figures is around 41 % exact match. A good number here
   is necessary, not sufficient, and must never be quoted as accuracy on literature.
   (This paragraph claimed "16/16" until 2026-12-03. It was never true — §1's own table above
   reports two incorrect readings on this very set, 0.739 and 0.036 — and the run below measured
   14/16. The number was carried over from an earlier set and nobody reconciled it with the table
   three screens up.)
2. **6 screenshots of figures from real papers.** Ground truth for five of them was written down
   on 2026-12-03 (`ocsr-ground-truth.csv`, with the basis for each row recorded beside it) and
   they are now scored. The sixth is a Markush drawing with an explicit R group, so it has no
   single correct answer and is deliberately left unscored — the comparability gate excludes it
   from the vote for the same reason.

```
python tools/measure_consensus.py --images paper_images/ \
       --truth docs/ocsr-ground-truth.csv --out docs/ocsr-consensus-figures.md
```

**Run 2026-12-03** against both engines on Apple MPS, MolScribe then MolNexTR, checkpoint verified
by SHA-256 against the HuggingFace LFS object id. Full output: `ocsr-consensus-renders.md` and
`ocsr-consensus-figures.md` in this directory. Median 6.0 s per image for the pair.

#### 16 rendered drugs — did the tier predict a correct reading?

| Tier | n | shown reading exactly right |
|---|---|---|
| `agreed` | 12 | **12 / 12** |
| `disagreed` | 2 | 2 / 2 |
| `single` | 2 | **0 / 2** |

Both failures in the whole set landed in `single`, and nothing in `agreed` was wrong. That is the
result the tier was built to produce, on n = 16 and on easy images — stated as a count, not as a
precision.

`disagreed` being right twice is not the tier working, it is `primary()` working: the shown
reading is MolScribe's, and on this set MolScribe was the engine that was right. The tier's job
there was to say "look at this", which it did.

#### What each engine contributed

| | exactly right |
|---|---|
| MolScribe alone | 14 / 16 |
| MolNexTR alone | 12 / 16 |
| at least one engine | 14 / 16 |
| both engines | 12 / 16 |

**MolNexTR did not read a single molecule correctly that MolScribe got wrong** (at-least-one is
14/16, the same as MolScribe alone). On this set its entire contribution is disagreement — a
second opinion that catches the first one being wrong, not a better reading. That is what it is
there for, but it means MolNexTR is not a fallback and must not be presented as one.

#### 6 real journal figures — now scored

`agreed` 2 · `disagreed` 2 · `single` 1 · `none` 1. Five carry ground truth
(`ocsr-ground-truth.csv`); the sixth is a Markush drawing and has no single answer.

| Tier | n | shown reading exactly right |
|---|---|---|
| `agreed` | 2 | 2 / 2 |
| `disagreed` | 2 | 1 / 2 |
| `single` | 1 | 1 / 1 |

**These are counts on n = 5, not rates.** Two correct out of two `agreed` readings is not a
precision; it is two readings.

| | exactly right |
|---|---|
| MolScribe alone | 4 / 5 |
| MolNexTR alone | 2 / 5 |
| at least one engine | 4 / 5 |
| both engines | 2 / 5 |

On `11.21.02` **both engines were wrong, in different ways** — MolScribe invented the `CCC.`
fragment, MolNexTR read the indole's nitrile as a hydroxyl — and the tier still said `disagreed`
and put both readings in front of the user. A tier is useful when neither engine is right, which
is the case a second engine cannot fix and a model's own score never flags.

> **The ground truth is not yet confirmed by the owner.** Four of the five were read off the
> figures; one (`11.19.05`) was built independently from the sequence the figure labels and
> matched to the engine's reading by InChIKey, so it stands on its own. The numbers above move if
> a reading is corrected. `confirmed_by_owner` in the CSV is `no` for every row until a chemist
> has signed them off.

The case this whole feature was built for appears in the output. On `11.21.02`, MolScribe reads a
disconnected `CCC.` fragment that is not in the drawing and scores that reading **0.579** — higher
than the 0.386 and 0.301 it gave two *correct* readings elsewhere in the same set. MolNexTR reads
the same figure without the stray fragment. The score ranked the fabrication above the truth; the
tier called it `disagreed` and put both readings in front of the user. §1's measurement is
reproduced exactly, now with the second engine actually present.

The comparability gate also held on real input: `11.20.03` is a Markush drawing, both engines
placed an `*`, and both were excluded — `none`, rather than two engines "agreeing" on where an
undrawn R-group went.

#### What the model's own score would have said

On clean renders the score does separate: 0.860–0.914 for the 14 right, 0.036–0.739 for the 2
wrong. On the real figures, with ground truth attached for the first time, the ranges **overlap
completely**: correct readings scored 0.301–0.740 and the wrong one scored 0.579. A threshold
fitted to the render set would pass the fabrication and reject two correct readings — which is
why there is no threshold.

### What is still missing after this run

- **22 images is a sample, not a validation.** Every figure quoted from it carries its n. The
  real-figure half of it is **five scored images**. Nothing derived from five images is a rate.
- **The real-figure ground truth has not been checked by a chemist.** Four of the five rows were
  read off the drawings by eye; a mistake there would silently move every number computed from
  them. `confirmed_by_owner` stays `no` until that happens.
- **Hand-drawn structures are untested entirely.** Neither engine was trained on them. That is
  DECIMER's job and it is not built yet, so the app's "Pencil sketch" mode currently runs two
  models outside their training distribution.
- **Correlated errors are unmeasured.** Knowing how often both engines are wrong *in the same way*
  needs a set where they agree and are both wrong, which this sample is too small to populate.
- **A MolNexTR reading carries no atom-level uncertainty.** Established against the real
  checkpoint on 2026-12-03: its per-atom scores index the decoder's graph nodes, while the molfile
  it writes is built from the predicted SMILES and uses that ordering, and there is no dependable
  mapping between the two. `contract.molfile_aligned` therefore rejects the pair and the geometry
  is withheld, so when MolNexTR is the primary reading the structure is drawn without highlights.
  The app says so in words rather than leaving the absence to be read as "nothing was uncertain".
  This only bites when MolScribe's own reading fails the comparability gate, since otherwise
  MolScribe is primary and its geometry does align.
