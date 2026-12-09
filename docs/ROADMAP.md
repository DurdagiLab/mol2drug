---
name: mol2drug-roadmap
description: Plan for rebuilding Mol2Drug v1's feature set on the v2 core, with the UI redesign and the route to a store release
---

# Mol2Drug v3 — plan

Written 2026-11-30, after the v2.2.0 audit fixes (see CHANGELOG 2.2.1) and the first real run of the
OCSR model and the app. Supersedes nothing in `Mol2Drug_SPEC.md`; that document stays the record of
what v2 fixed and what it still cannot do.

## 0. Decisions already taken

| Decision | Choice | Consequence |
|---|---|---|
| Platforms | iOS + Android, one Expo codebase | Native tab bar and native stack; web deferred, not designed out |
| Docking (old steps 6–7) | Deferred to the last phase | Everything before it ships without a job queue |
| Identity | Anonymous per-device id + server quota | No accounts, no personal data; App Attest on iOS, Play Integrity on Android |
| Old assets | Model, training data, receptors, old designs exist and will be supplied | Phase 4 and 6 are blocked on them, nothing earlier is |

## 1. Principles

These govern every screen and every endpoint. They are the product, not a style guide.

1. **A missing number stays missing.** No default, no zero, no "approximately". `None` reaches the UI
   as `—` with a reason. (v2.2.1 had to enforce this three more times: metal descriptors, unscored
   atoms, parent selection.)
2. **Computed and predicted are different kinds of claim, and look different.** RDKit descriptors are
   deterministic functions of the structure; a model output is an estimate from a fitted model with a
   domain and an error bar. They never share a visual treatment.
3. **Every model ships with a model card** — training set, size, split, metric, test score, date,
   applicability domain — reachable from the number it produced, in one tap.
4. **The structure is verified before anything is computed from it.** OCSR on real literature is
   ~41 % exact-match at the state of the art, so an unverified structure makes every downstream number
   meaningless. Verification is a screen, not a banner.
5. **Alerts are not verdicts.** Aspirin triggers four structural alerts in RDKit's catalogues. The UI
   says what matched and what that substructure is associated with; it never scores a molecule's worth.
6. **Research use only.** No clinical, diagnostic or therapeutic claim anywhere in the product.

## 2. Old feature set → new design

| v1 feature | v3 treatment | Why it changes |
|---|---|---|
| Panel 1: pick Disease or Toxicity first | Removed as an entry point. Analyses are sections on a verified molecule. | You cannot choose an analysis before you have a structure to analyse. The old flow forced a choice that nothing depended on yet. |
| Panel 2: disease/target list, 1 working + 16 "coming soon" | A target picker inside the Activity section, listing only models that exist. | Sixteen disabled disease names in a medical-adjacent app is a credibility and store-review liability. A roadmap note belongs on a website, not in the product. |
| Panel 3: title, description, upload, SMILES, send | Split: **Capture** (image or SMILES) → **Verify** → **Analysis**. Title and notes move to the saved record. | Title/description before analysis is data entry with no payoff; after analysis it is a useful label. |
| Panel 4: "mol2drug thinks" wait screen | Inline progress on the Verify→Analysis transition. Long jobs (docking, phase 6) get a job card that survives leaving the screen. | A blocking full-screen wait for a 2.5 s request is dead time; a blocking wait for a 3-minute docking run is a bug. |
| Panel 5: report + PDF | Report screen, server-rendered PDF, share sheet. | Unchanged in intent. |
| Step 1: DECIMER OCSR | MolScribe stays primary; add a second engine and an **agreement gate**; DECIMER for hand-drawn only. | See §3.2. On real literature DECIMER is well behind MolScribe; its value is independence and hand-drawn, not accuracy. |
| Step 2: RDKit 2D SVG | Already in v2, better (dark/light, problem-atom highlighting). Add zoom/pan and side-by-side compare with the source image. | — |
| Step 3: anti-cancer score, CatBoost on 145 U251 points | Kept, behind a model-plug-in interface, re-validated, and presented as evidence rather than a probability. | See §3.4. A 0–1 number from n=145 with no external test set is not a probability and must not be drawn as one. |
| Step 4: Tanimoto + t-SNE map | Similarity search on a standardised parent structure; chemical-space map from a **model fitted once offline** with out-of-sample projection. | See §3.3. Refitting t-SNE with the query included is the single clearest methodological error in v1. |
| Step 5: six ADME descriptors | Already in v2 with the definitions corrected (Lipinski HBD/HBA, Crippen naming, Ertl TPSA scope) plus QED and Veber. | v1 used `Descriptors.NumHDonors/NumHAcceptors`, which are not Lipinski's counts, under a "Lipinski" heading. |
| Step 6: OpenBabel 3D + ADFR docking | Phase 6, on AutoDock Vina 1.2.7. | See §3.5. |
| Step 7: ProteinsPlus interaction diagram | Phase 6, with docking. | Terms of use for a commercial mobile client must be settled first. |

## 3. Scientific decisions that change the old design

### 3.1 Verification replaces the uncalibrated score

v2 shows MolScribe's raw score labelled "uncalibrated", because it is. Measured on our own clean
renders it sits at 0.87–0.88 **for structures that were recognised perfectly** — it does not separate
right from wrong, so it cannot carry the user's trust.

Replace it with cross-model agreement, which is measurable and published: on real document images,
agreement between independent OCSR engines reaches AUROC ≈ 0.92 as a correctness signal, while
re-rendering the predicted SMILES and comparing images is ≈ 0.55, i.e. useless. Reported operating
points: ≥2 engines agreeing → precision ≈ 0.89 at 82 % coverage; ≥3 → ≈ 0.985 at 52 %.
(Guan et al., arXiv 2608.22183, 2026 — to be re-read in full before implementation.)

Implementation rules, taken from that work:
- Compare **stereochemistry-preserving InChIKeys**, not SMILES strings.
- Gate before voting: parses in RDKit, no dummy atoms, ≥6 heavy atoms, reject degenerate repeated
  fragments. Without the dummy-atom gate, engines agree readily on R-group garbage.
- Winner is the modal key; the tier is how many engines produced it.
- Agreement is a partition, not a correction: engines can share an error. The UI says "3 of 3 engines
  read the same structure", never "correct".

### 3.2 Which OCSR engines

| Engine | Role | Runtime |
|---|---|---|
| MolScribe 1.1.1 | Primary. Best or joint-best on real documents in every independent evaluation. | Current torch service |
| MolNexTR | Second opinion. PyTorch, Apache-2.0, scores at MolScribe's level, same process/runtime. | Same torch service |
| DECIMER 2.8.1 | Third voter and the only open hand-drawn model. | **Separate container** |

DECIMER must not be imported into the torch process: it sets `CUDA_VISIBLE_DEVICES` at import and
pins TensorFlow versions that drag numpy, OpenCV and protobuf backwards. It already has the right
shape in this repo — another HTTP service behind the same contract.

Multi-structure pages (one image, several molecules) is a real gap: MolScribe assumes one structure.
Prefer a PyTorch detector (MolDetect lineage) over `decimer-segmentation`, which pins TensorFlow ≤2.15.1.

### 3.3 Chemical-space map, done correctly

v1 refit t-SNE on the training set **plus the query** for every request. t-SNE has no out-of-sample
transform, so this is not "placing the molecule on the map": the whole map is recomputed each time.
Two consecutive runs of the same molecule can land anywhere, the axes mean nothing, and the apparent
cluster is an artifact of that run's optimisation. It is also O(n²)-ish work on every request.

Correct: fit **once, offline**, persist the fitted model, and project the query through it.
`openTSNE` has a real `.transform()` and keeps the familiar t-SNE look; `umap-learn` has `.transform()`
too and is faster; PCA is exact and trivially reproducible. Choose openTSNE for visual continuity with
v1, and state on the screen what the map was fitted on. Must be stored server-side: the fitted
embedder, the reference fingerprints, and the reference embedding.

Similarity itself: ECFP4 (Morgan radius 2, 2048 bits) Tanimoto on the **standardised parent**
structure. Standardisation matters — aspirin vs its carboxylate scores only 0.69 on raw input. State
the fingerprint and radius next to the number; a Tanimoto without its fingerprint is not a quantity.

### 3.4 The activity model, presented honestly

n = 145, one cell line (U251), topological-torsion fingerprints, 5-fold CV ensemble. What that
supports and what it does not:

- A 5-fold CV score on 145 points is an optimistic estimate of performance on *similar* compounds, not
  an error rate for new chemistry.
- Minimum before the number is shown to anyone: **scaffold** split (random splits on small congeneric
  sets inflate everything), y-randomisation to show the model beats a shuffled label, an explicit
  **applicability domain** (e.g. distance-to-training-set in fingerprint space), and a calibration
  check if the output is to be read as a probability.
- Presentation: the nearest training neighbours **with their measured activities** are the evidence a
  chemist can actually check. Show those first, the model's estimate second, as a band not a point,
  with the AD verdict ("inside / on the edge / outside the training domain") on the same card.

The same interface carries any later model. Required per model: `id`, task, units, training set and
size, split, metric and test score, date, AD method, citation.

Open-source ADMET models (hERG, Ames, DILI, LD50, …) can fill the old "Toxicity" mode. Realistic
ceilings from the TDC leaderboards — hERG AUROC ≈ 0.88, Ames ≈ 0.87, LD50 MAE ≈ 0.55 log units,
DILI ≈ 0.96 but on only 475 compounds — are the numbers that belong on the model cards. Dataset
licensing needs a check before shipping: TDC labels most ADMET sets CC BY 4.0, but for over half the
upstream rights are undetermined, and the AstraZeneca/ChEMBL-derived sets may carry share-alike terms.

### 3.5 Docking (phase 6), recorded now

- **AutoDock Vina 1.2.7** via conda-forge (package name `vina`): Apache-2.0, native osx-arm64 and
  linux-64 Python 3.11 builds, no GPU needed, actively developed. `pip install vina` has **no macOS
  wheels** — use conda-forge.
- **smina and gnina are GPL** (they link OpenBabel), which rules them out of anything bundled.
  Uni-Dock ≥1.2.0 is Apache-2.0 and is the GPU path if throughput ever demands it (Linux + NVIDIA).
- A docking score is **not** a binding affinity and must never be labelled as one. The honest framing,
  with its re-docking and screening-enrichment limits, goes in the model card before the feature ships.
- Shell out to a docking binary behind one adapter so the licence surface stays at a process boundary.

## 4. Design

Keep the two palettes (they pass contrast checks). Everything else about the UI is rebuilt.

### 4.1 Information architecture

```
Tab bar (native UITabBarController / Material)
├── Scan        stack: Capture → Verify → Molecule
├── Library     stack: list/search → Molecule
└── Settings    stack: language, theme, data & privacy, about, model cards
```

**Capture** — one primary action, three sources (camera, photos, SMILES). Paper/hand-drawn is chosen
here because it changes preprocessing. Nothing else on the screen.

**Verify** — the screen the product turns on. Source image and rendered structure in one view,
switchable and zoomable, problem atoms highlighted in both. Agreement tier, the engines' readings when
they differ, SMILES editable with live re-validation. One primary action: *Confirm structure*.

**Molecule** — large-title stack screen, sections in iOS inset-grouped style:
hero (structure, identity, verification state) · Identity · Properties · Drug-likeness ·
Structural alerts · Predictions · Similar compounds + chemical space · Report.
Each section is a card that can be absent — a section with nothing to say is not rendered empty.

### 4.2 Design tokens

Current palette names (`bgPrimary`, `accentCyan`, …) are promoted to semantic roles, so a component
never names a colour: `surface/base|raised|sunken`, `content/primary|secondary|tertiary`,
`accent/default|onAccent`, `status/ok|warn|error|info`, `border/subtle|input|accent`.

**Type** — the iOS scale on the system font (`system-ui`), never bundled SF Pro files:
largeTitle 34/41 · title1 28/34 · title2 22/28 · title3 20/25 · headline 17/22 semibold ·
body 17/22 · callout 16/21 · subhead 15/20 · footnote 13/18 · caption1 12/16 · caption2 11/13.
SMILES and InChI in `ui-monospace`; every table and tile number gets `fontVariant: ['tabular-nums']`
so digits stop jittering. Dynamic Type must scale all of it.

**Spacing** 4 pt grid; screen gutter 16; card padding 16; section gap 24; min touch target 44.
**Radii** 8 / 14 / 20 / pill, as now.

### 4.3 Motion

- Screen transitions: the **native stack**, not a JS animation. Large-title collapse, back-swipe and
  the sheet detents come free and are what "feels Apple".
- Sheets: `presentation: 'formSheet'` with detents for SMILES editing and export.
- Content: Reanimated entering transitions, 200–280 ms, standard ease; springs only where a gesture is
  being continued. Everything respects *Reduce Motion*.
- Haptics: selection on segment change, success on confirm, warning on a failed validation. Nothing on
  scroll or on ordinary taps.
- The 2D structure and the chemical-space map share one pinch/pan implementation built directly on
  gesture-handler + Reanimated shared values.

### 4.4 Verified package choices (re-check at install time with `npx expo install`)

Expo SDK 58 / RN 0.88 / React 19.3, all available in Expo Go:
`expo-router` (native stack + native tabs) · `react-native-reanimated` 4.x **with
`react-native-worklets` as a separate required peer** · `react-native-gesture-handler` 3.x
(**hook API** `usePanGesture`/`usePinchGesture`; `Gesture.Pan()` is the legacy path) ·
`@shopify/react-native-skia` for the scatter plot (victory-native is **not** Expo Go compatible) ·
`react-native-svg` for the structure · `expo-print` + `expo-sharing` · `expo-sqlite` ·
`expo-secure-store` · `expo-symbols` · `expo-haptics` · `expo-image-manipulator` (contextual API;
`manipulateAsync` is deprecated).

Two constraints to design around: **`expo-camera` does not run on the simulator**, so camera work needs
a physical device; and `expo-print` renders through WKWebView, so report images must be inlined as
base64 — which is an argument for rendering the PDF server-side and keeping `expo-print` as the
offline fallback.

Do not write, anywhere: `@react-navigation/*` imports, `Gesture.Pan()`, `manipulateAsync`,
`FileSystem.documentDirectory`, RN's own `SafeAreaView`, `expo-av`, `InteractionManager`,
deep imports into `react-native/Libraries/*`.

## 5. Phases

Each phase ends with something runnable and verified. "Verified" means a test, a measurement, or a
screenshot of the real app — not a code review.

### Phase 1 — Foundations and the redesign
1. Design-token layer and typography scale; convert the existing palette to semantic roles.
2. `expo-router` skeleton: native tabs, three stacks, large titles, form sheets.
3. Data layer: `expo-sqlite` for records, file storage for images, AsyncStorage for preferences only.
   Current history stores whole results including SVG strings in one AsyncStorage JSON blob; that does
   not survive real use.
4. Capture → Verify → Molecule flow, with the structure/source compare view and shared zoom/pan.
5. Component inventory: card, inset list row, tile, badge, segmented control, sheet, empty state,
   skeleton loader, error state.
6. Accessibility pass: Dynamic Type, VoiceOver labels on every control, Reduce Motion, contrast re-check.

*Verified by:* the app running both themes and both languages on simulator and device, `tsc --noEmit`
clean, `expo-doctor` clean, and a VoiceOver walkthrough of the Scan flow.

### Phase 2 — Scientific depth, deterministic only
1. Standardisation pipeline (parent selection, neutralisation, documented tautomer policy) as the one
   entry point for every downstream computation.
2. Structural alerts from RDKit's FilterCatalog (PAINS A/B/C, Brenk, NIH, ChEMBL sets — 1585 rules
   present in the installed RDKit), with per-alert explanation and the "not a verdict" framing.
3. Similarity search and the chemical-space map on a fitted, persisted projection.
4. Report generation and PDF export.

*Verified by:* reference-value tests against published alert hits, a determinism test showing the same
molecule projects to the same coordinates across runs, and a generated PDF opened on device.

### Phase 3 — OCSR consensus  *(mostly built — see `OCSR-CONSENSUS.md`)*
1. **Done.** MolNexTR in the existing torch service behind a shared engine interface. It pins the
   same `timm` / `albumentations` / `OpenNMT-py` as MolScribe, so one container serves both.
2. **Done.** Agreement gate on stereochemistry-preserving InChIKeys with the comparability filter;
   the API carries the tier, every engine's own reading, and which engine's reading is shown.
3. **Done.** UI: the tier replaces the (never displayed, measured-useless) score; a disagreement
   draws both structures side by side with nothing preselected and Confirm held back until one is
   chosen. The provenance follows the molecule into the saved record and the printed report.
4. **Open.** Run the measurement with both engines and write the numbers into
   `OCSR-CONSENSUS.md` §4. Until that is done the signal is built but unmeasured, which is the
   state the old confidence score was in.
5. **Open.** Ground truth for the six paper figures, so agreement on them can be scored rather
   than merely counted.
6. **Open.** DECIMER container for hand-drawn structures. Neither current engine was trained on
   them, so "Pencil sketch" currently runs both models outside their training distribution.

*Verified by:* a labelled set of our own images measuring coverage and precision per tier, kept in the
repo so the numbers can be re-measured. The harness exists (`tools/measure_consensus.py`) and has
been run single-engine; the two-engine run is item 4.

### Phase 4 — Prediction models
1. Model plug-in interface and model-card schema; model cards rendered in the app.
2. Your CatBoost model: re-validation (scaffold split, y-randomisation, applicability domain,
   calibration), then integration with nearest-neighbour evidence.
3. Optionally, open ADMET endpoints for the Toxicity mode, with their licence position settled.

*Verified by:* a validation report committed next to the model, reproducible from the training data.

### Phase 5 — Production
1. Anonymous device identity, server-side quota, App Attest / Play Integrity.
2. Privacy: images not retained by default, retention and deletion documented, KVKK and GDPR texts,
   in-app data controls.
3. Research-use-only disclaimer, surfaced where predictions appear.
4. App icon, splash, bundle identifier you own, software licence chosen.
5. EAS build profiles, CI (tests + typecheck on every push), backend deployment, error monitoring.

*Verified by:* a TestFlight / internal-track build installed from the store pipeline.

### Phase 6 — Docking
Async job infrastructure, Vina 1.2.7 adapter, receptor library from your existing targets, pose
viewer, interaction diagram, and the docking-score model card.

## 6. Risks that must not be discovered late

| Risk | Handling |
|---|---|
| Medical-claim perception in store review | Research-use-only framing from phase 1; no disease names in the UI without a model behind them |
| Uploaded images are personal data under KVKK/GDPR | Do not retain by default; decide retention before any external tester |
| Dataset licences for shipped models | Settle per dataset in phase 4; ChEMBL-derived sets may be share-alike |
| OCSR accuracy on real pages (~41 % state of the art) | Verification screen and the agreement gate; never present a structure as read-and-correct |
| `expo-camera` has no simulator support | Keep a physical device in the loop from phase 1 |
| OCSR service has no auth and ignores `mode` | Lock it to the internal network in phase 5; `mode` is currently accepted and unused |
