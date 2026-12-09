---
name: mol2drug-validation
description: What has been measured about Mol2Drug's chemical output, against what, and what it does not establish
---

# Validation record

Re-run with `python tools/validate_chemistry.py [--with-ocsr]`. Last run 2026-12-01 against
ChEMBL-free references from PubChem, with the OCSR service on MPS.

Sixteen well-known drugs covering plain acids, stereocentres, fused heterocycles, halogens,
sulfur, a large flexible molecule and a zwitterion: aspirin, paracetamol, ibuprofen, naproxen,
caffeine, diclofenac, sulfamethoxazole, omeprazole, atorvastatin, metformin, amoxicillin,
warfarin, fluoxetine, morphine, levodopa, ciprofloxacin.

## 1. Are we describing the same molecule PubChem has?

**64 of 64 values agree** — InChIKey, molecular formula, molecular weight and exact mass, for all
sixteen. PubChem computes these with an independent toolkit from its own curated structures, so
this is a real cross-check rather than RDKit agreeing with itself.

Two tolerances are applied and both are rounding, not disagreement: PubChem prints molecular
weight to four significant figures, and RDKit uses the current IUPAC standard atomic weights
(C 12.011, N 14.007, H 1.008) where PubChem's table is the older longer form. That is about one
part in 10,000 — metformin is 129.17 here and 129.16 there.

## 2. Values that differ by definition, and by how much

These are not defects, but they are differences a user who cross-checks will see, so they are
bounded and asserted rather than waved through.

| Value | Here | PubChem | Why |
|---|---|---|---|
| logP | Wildman–Crippen (1999) | XLogP3 | Different methods. Ciprofloxacin: 1.58 vs −1.1 |
| Rotatable bonds | RDKit strict (excludes amide C–N and conjugated cases) | looser | Aspirin: 2 vs 3 |
| HBD / HBA | Lipinski (N–H + O–H; N + O) | Cactvs perception | Metformin: 5/5 vs 3/1 |
| TPSA | Ertl (2000), **N and O only** | Ertl, S and P **included** | Omeprazole: 77.10 vs 96.3 |

TPSA has a second, smaller source of difference: aromaticity perception. RDKit treats the amide
nitrogens of caffeine's pyrimidinedione ring as aromatic, giving 61.82 where the conventional
figure is 58.44; the same effect moves warfarin (67.51 vs 63.60) and ciprofloxacin (74.57 vs
72.88). **No RDKit aromaticity model reproduces the published figures**: switching to MDL fixes
warfarin and ciprofloxacin while breaking caffeine (56.22) and atorvastatin (110.10). The value we
report is a correct implementation of Ertl's descriptor under RDKit's perception; the properties
footnote in the app now says so, and the validation harness fails if a sulfur-free molecule drifts
more than 5 units from PubChem or if a sulfur-containing one ever comes out *higher* than PubChem
despite excluding sulfur.

## 3. Recognition from a clean render

**14 of 16 read correctly.** This is RDKit renders of known structures, which are far easier than
journal figures; it must not be quoted as accuracy on literature, where the state of the art is
around 41 % exact match.

The two failures are different in kind, and neither was silent:

| Drug | What happened | What the app showed |
|---|---|---|
| amoxicillin | Right constitution (C16H19N3O5S, same InChIKey skeleton), **wrong stereochemistry** | Model score 0.739, and five flagged features naming the stereocentres that were wrong — `[C@] (atom 4)` 0.79, `[C@H] (atom 22)` 0.83, `[C@H] (atom 6)` 0.85 |
| morphine | **Wrong constitution** — C17H16NO3 instead of C17H19NO3 | Model score 0.036, eighteen flagged features, plus `RADICAL_ELECTRONS` and `UNDEFINED_STEREO` warnings |

Amoxicillin is the case that drove a UI change: the structure is chemically valid, so the badge
read "Valid structure (RDKit)" in green while the stereochemistry was wrong. That badge states
only that RDKit sanitised the molecule, which says nothing about whether the drawing was read
correctly. Green is now reserved for a reading with nothing flagged; anything flagged reads as
"Check this reading" in amber.

## 3b. Six real journal figures — and what they overturned

Six screenshots the owner took from papers (two pentapeptides, one Markush structure with an R
group, three heteroaryl drug-like molecules; 202–340 px wide, grey backgrounds, residue labels
inside the figure). Kept out of version control: they are other people's copyrighted figures.

There is **no ground truth** for them yet, so this is not an accuracy measurement. What can be said
from reading the output beside the source:

| Figure | Score | Outcome |
|---|---|---|
| Met-Trp-Arg-Pro-Trp pentapeptide | **0.386** | Looks correct — every residue, the connectivity, both termini |
| Macrocyclic analogue of it | **0.301** | Macrocycle captured; ring size and attachment point need a chemist |
| Dichloropyrrole carboxamide with an R group | **0.897** | Correct, and the R group was read as a wildcard, so descriptors were withheld |
| Biaryl sulfonamide + bromothiophene | 0.674 | Looks correct |
| Benzimidazole + bromothiophene | 0.740 | Looks correct |
| Benzimidazole–indole | 0.579 | Main structure correct, plus an invented propane fragment |

**The score does not separate correct from incorrect here, and is close to inverted.** The two
lowest scores went to apparently correct readings of the hardest structures; the one clear
fabrication scored higher than both; the highest score belongs to the easiest figure.

This matters because the clean-render set in §4 suggested the opposite, cleanly enough that
deriving a confidence threshold from it would have looked reasonable. It would have been wrong.
The score stays labelled uncalibrated and no threshold is set from either set.

The invented propane also produced a concrete fix: a minor fragment made only of carbon and
hydrogen is not a co-former — counter-ions, water and the usual salt formers all carry a
heteroatom — so `SUSPECT_FRAGMENT` now warns about one. It warns rather than removing it, because
deleting part of a reading is a worse kind of silence.

## 4. What the model score did on clean renders, and what that does not prove

On this set the overall score separated cleanly:

| | n | score |
|---|---|---|
| read correctly | 14 | 0.860 – 0.914 |
| misread | 2 | 0.739 and 0.036 |

**This is not a calibration and no threshold has been set from it.** Two failures cannot establish
one, the images were clean renders rather than journal figures, and neural scores are generally
over-confident (Guen et al., ICML 2017). The number stays labelled as an uncalibrated model score.
What it does say is that a threshold may be worth deriving once there is a labelled set of real
images, and that the per-atom confidences pointed at the right atoms in the one stereochemistry
failure — which is the behaviour the Verify screen depends on.

## 5. What this does not establish

- The six real figures in §3b have **no ground truth**, so nothing there is an accuracy figure.
  Getting one needs the compound identifiers from the papers, or a chemist confirming each reading.
- Those figures are also screen-resolution crops (202–340 px). Publication-resolution images would
  be a fairer test and would probably read better.
- Hand drawings and phone photographs have not been tested at all.
- Sixteen drugs is a smoke test for correctness, not a benchmark.
- Properties are computed for the structure **as drawn**: no tautomer or protonation-state
  enumeration, so a molecule drawn in a different tautomer gets different numbers, correctly.
- The quota, the alerts and the similarity search are covered by their own tests, not by this run.
