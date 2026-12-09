---
name: mol2drug-discovery-pipeline
description: Design for the target prediction, ADMET and docking layers — what replaces v1's disease modes, and why
---

# From a picture to a target hypothesis

Written 2026-12-02. This is the design for the three layers that turn a confirmed structure into
something a medicinal chemist can act on. It replaces v1's "pick a disease, get a score from a
model trained on 145 compounds" with a chain where **every step shows its evidence**.

```
image → OCSR consensus → VERIFY (a person confirms) → molecule
                                                        ├── properties + 8 published rules   [done]
                                                        ├── structural alerts                 [done]
                                                        ├── similar approved drugs            [done]
                                                        ├── ADMET and toxicity predictions    [new, §2]
                                                        ├── predicted targets, with evidence  [new, §1]
                                                        └── docking against a chosen target   [new, §3]
```

The order matters. Targets come from measured activities of similar compounds, so the similarity
layer already built is the foundation. Docking is only offered *after* a target is chosen, because
docking without a target is a question with no subject.

---

## 0. Two findings that set the shape

**SwissTargetPrediction cannot be used.** Its Terms of Use (last updated 28 November 2023) are
explicit on both counts that matter:

> "not to use any form of web crawler or other data retrieval tool or service to access
> SwissTargetPrediction in any automated manner"

> Permitted Use "shall mean the use of SwissTargetPrediction for the following purposes:
> (i) private study and (ii) internal research, whether on a commercial or non-commercial basis."

> "not to copy or modify any portion of the Content and Licensed Materials in order to provide
> similar or identical services to SwissTargetPrediction"

An app querying it per user is automated access, is neither private study nor internal research,
and provides a similar service. There is also no documented REST API. SwissADME's terms are the
same in substance. Both are off the table, and so is scraping them.

**gnina is GPL, from its own README:**

> "gnina is dual licensed under GPL and Apache. The GPL license is necessitated by the use of
> OpenBabel (which is GPL licensed). In order to use gnina under the Apache license only, all
> references to OpenBabel must be removed from the source code."

That is not fatal here. GPL obligations attach to *distribution*, and there is no network clause
(gnina is GPL-2.0, not AGPL). The binary runs on the owner's own workstation and is never shipped
to a user, so the app invokes it as a separate process and distributes nothing. **This is a
reading, not advice — have counsel confirm it before release**, and keep the adapter in §3 so
swapping to Uni-Dock (Apache-2.0, GPU) costs an afternoon rather than a rewrite.

---

## 1. Target prediction, built from ChEMBL

Losing SwissTargetPrediction is a better outcome than it looks. Its method is ligand-based: find
known actives similar to the query, report their targets. We already have the machinery — ECFP4,
Tanimoto, a ChEMBL loader — and building it ourselves means we can show the evidence instead of a
bare probability.

### What the user sees

Not "this molecule targets EGFR, 87 %". Instead:

> **EGFR** — 6 known inhibitors resemble this molecule
> Closest: gefitinib, Tanimoto 0.71, IC50 33 nM · erlotinib 0.64, IC50 2 nM · …
> *Based on measured activities in ChEMBL 37. Resemblance is not activity.*

The ligands and their measured numbers are the finding; the ranking is a convenience. A chemist can
dismiss the whole thing in one glance if the neighbours look wrong, which is impossible with a
score.

### Method

Standard ligand-based target prediction, the same family as SEA and SwissTargetPrediction:

1. **Reference set.** ChEMBL activities filtered to: single protein targets, `pchembl_value ≥ 6`
   (1 µM or better), assay confidence ≥ 8, no duplicate compound–target pairs. Roughly 10⁶
   activity rows over ~10⁴ targets; the compound set is a few hundred thousand structures.
2. **Fingerprint.** ECFP4, 2048 bits, on the neutralised largest organic fragment — the same
   standardisation the similarity layer already uses, so a salt matches its own free acid.
3. **Query.** Tanimoto against the reference compounds; keep neighbours above a stated cut-off
   (0.4 is the usual floor for "worth looking at" with ECFP4, and it is reported, not hidden).
4. **Aggregate by target.** For each target hit by at least one neighbour: number of similar
   actives, the best similarity, and the neighbours themselves with their measured values.
5. **Rank** by evidence count and best similarity. No probability is produced, because we have not
   calibrated one and the published approaches that do (SEA's E-value) need a background model we
   would have to validate ourselves before trusting.

### What must be said next to it

- Similarity is not activity. Neighbours that look alike can differ by orders of magnitude.
- Absence is not evidence of absence: ChEMBL only contains targets someone has assayed. A novel
  scaffold may return nothing and still bind something.
- The data is biased towards well-studied targets — kinases are over-represented by a wide margin.
- ChEMBL is CC BY-SA 3.0. We query it server-side and do not redistribute it; attribution appears
  in the app, and the release used is recorded with the build.

### Storage

A compressed table (compound id, fingerprint, target id, pchembl) plus a target dictionary. A few
hundred MB — fine on the workstation, built by a script like `tools/build_reference.py` and kept
out of git for the same licence reason.

---

## 2. ADMET and toxicity

**ADMET-AI** (Swanson et al., *Bioinformatics* 2024) is **MIT licensed**, as is **Chemprop**
underneath it. Both are pip-installable and self-hostable, so nothing leaves the workstation.

Open question to settle before shipping: the repository states no licence for the **pretrained
weights**, only for the code. Two routes, in order of preference:

1. Ask the authors to state the weights' licence (one e-mail, and the answer benefits everyone).
2. Retrain from the TDC datasets ourselves — the pipeline is published and the data is available.
   Slower, but then both code and weights are ours and the dataset terms are the only question.

Dataset terms are the real risk and must be settled per endpoint: TDC labels most ADMET sets
CC BY 4.0, but for over half the upstream rights are undetermined, and the AstraZeneca/ChEMBL-derived
sets may carry share-alike. Shipping only endpoints whose data is cleanly CC BY 4.0 is the safe
first cut.

### Presentation

Every endpoint gets a **model card**, reachable in one tap from the number:

| Field | Example |
|---|---|
| Endpoint | hERG blockade |
| Model | Chemprop-RDKit (ADMET-AI), ensemble of 5 |
| Trained on | TDC hERG, 648 compounds |
| Split | Scaffold, 5 seeds |
| Test metric | AUROC ≈ 0.88 |
| Applicability | Distance to training set in ECFP4 space |
| Licence | Code MIT; dataset per TDC |

And the rules that already govern the rest of the app apply unchanged: a prediction is visually
distinct from a computed descriptor, an out-of-domain molecule gets a stated refusal rather than a
number, and nothing is aggregated into a "safety score".

**DILI deserves a specific warning in its own card.** Its TDC set is 475 compounds. A reported
AUROC near 0.96 on 475 compounds with a scaffold split is a number about that set, not about
chemistry at large, and the card must say so rather than letting 0.96 do the talking.

---

## 3. Docking

Offered only once a target is chosen — from §1, or picked by the user from the receptor library.

### Engine

**gnina** on the owner's NVIDIA workstation, invoked as a separate process behind one adapter
interface, with Uni-Dock (Apache-2.0) as the drop-in alternative if the GPL reading does not
survive counsel. Vina 1.2.7 stays as the CPU fallback for development on the Mac, where neither
gnina nor Uni-Dock runs.

gnina's advantage is CNN rescoring, which improves pose selection over Vina's scoring function.
It does **not** turn a docking score into a binding affinity.

### The model card, which is the point

A docking score is not a binding affinity, and the card says so before it shows a number:

- In community blind tests, docking programs have been useful for enriching actives in a virtual
  screen while **failing to rank ligands by affinity** — nanomolar inhibitors could not be
  consistently placed above micromolar ones.
- Correlations with measured affinity that look good (Pearson ≈ 0.75–0.89) are usually reported on
  training sets or on crystal poses; substituting docked poses degrades them.
- Precise citations go in the card when the feature is built; the claim above is already enough to
  rule out presenting kcal/mol as a predicted affinity.

So the UI reports the pose, the contacts, and the score **labelled as a scoring-function value for
ranking within one target**, never as ΔG or Kd.

### Architecture

Docking takes minutes, which the current request/response API cannot hold:

- `POST /api/v1/jobs/dock` → 202 with a job id
- `GET /api/v1/jobs/{id}` → queued / running / done / failed, with progress
- A single worker on the GPU, one job at a time, with a queue and a per-device cap so one user
  cannot occupy the workstation
- The app shows a job card that survives leaving the screen; the result lands in the molecule
  record

3D conformers come from RDKit ETKDG, not OpenBabel — RDKit is BSD, OpenBabel is GPL, and we only
want the GPL surface at the one process boundary where gnina already puts it.

### Receptors

The owner has PDB files and ADFR `.trg` grids. Grids are ADFR-specific; gnina and Vina take a
receptor PDBQT plus a box. Preparation (protonation, charges, box definition) is scripted once per
target and committed, so a docking run is reproducible and the box is not re-guessed per request.

---

## 4. OCSR consensus, including DECIMER

Unchanged from the earlier plan and still the highest-value scientific work, now with evidence from
the owner's own journal figures: **the model score does not separate correct from incorrect on real
images** — the two lowest scores went to correct readings and the one clear fabrication scored
higher than both. A threshold would have been wrong. Agreement between independent engines is the
measurable alternative.

- **MolScribe** stays primary.
- **MolNexTR** second (PyTorch, Apache-2.0, same runtime, same accuracy class).
- **DECIMER** third, in its own container — it must never be imported into the torch process,
  because it sets `CUDA_VISIBLE_DEVICES` at import and pins TensorFlow versions that drag numpy,
  OpenCV and protobuf backwards. It is also the only open model trained on hand-drawn structures,
  which is the one capability the app claims and has never tested.
- Vote on **stereochemistry-preserving InChIKeys**, with the published validity gate: parses, no
  dummy atoms, ≥6 heavy atoms, reject degenerate repetition.
- The UI replaces the uncalibrated score with the agreement tier, and shows the engines' readings
  side by side when they disagree.

---

## 5. Order of work

| # | Work | Why here | Blocked on |
|---|---|---|---|
| 1 | Harden the server: OCSR service network isolation, readiness endpoint, App Attest | The workstation is about to be exposed and the OCSR service has no authentication at all | — |
| 2 | OCSR consensus (MolNexTR → agreement gate → DECIMER container) | Everything downstream rests on the structure being right; measured to be the weakest link | — |
| 3 | Target prediction from ChEMBL | Turns the app from "what is this molecule" into "what might it do", and reuses the similarity layer | — |
| 4 | ADMET and toxicity with model cards | Answers the toxicity question honestly; independent of 3 | Weights licence, dataset terms |
| 5 | Docking jobs on gnina | Only meaningful once a target exists | 3, receptors, counsel on GPL |
| 6 | The owner's CatBoost model as one more plug-in | It is one model among several now, not the centrepiece | Model and training data |
| 7 | Finish phase 1 and ship | Accessibility, crop step, store | Developer accounts |

The owner's activity model moves from being the product's core to being one plug-in beside the
others — which is a promotion in honesty, not a demotion: n = 145 on one cell line cannot carry a
whole product, but it is a perfectly reasonable thing to show beside a target hypothesis and a
toxicity panel, with its own card stating what it was trained on.
