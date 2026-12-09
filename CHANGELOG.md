# Changelog

## 3.0.0-dev — app rebuilt (in progress)
Plan: `docs/ROADMAP.md`. Phase 1 (foundations and redesign), part of phase 2 and the recognition
half of phase 3 are in; tests: backend 148, OCSR service 59, app 33.

**Two engines read every image, and the app says whether they agreed** (`docs/OCSR-CONSENSUS.md`)
- MolScribe's own confidence score is not used as a verdict and no threshold was ever set on it.
  On clean renders it separated correct readings (0.860–0.914) from incorrect ones (0.739, 0.036);
  on screenshots of real journal figures it inverted — the two correct readings scored 0.301 and
  0.386 and a reading that invented a propane chain scored 0.579. A threshold fitted on the clean
  set would have rejected both correct readings and passed the fabrication.
- MolNexTR (Apache-2.0) joins MolScribe in the same service. The two pin identical versions of
  `timm`, `albumentations` and `OpenNMT-py`, which is why one container suffices; this was checked
  before the work started, because a conflict would have meant a different plan. DECIMER, the
  planned third engine, does not share them and will need its own container.
- The vote is on stereochemistry-preserving InChIKeys behind a comparability gate (must parse, no
  R-groups, ≥4 heavy atoms, no four-identical-fragment artefact). Enantiomers report as
  `skeleton_only`, never as agreement: every property, rule and alert comes out identical for two
  enantiomers, so only the drawing can tell them apart.
- No probability is produced. The tiers are `agreed`, `skeleton_only`, `disagreed`, `single`,
  `none`, and the app prints "evidence, not proof" beside every one of them — engines trained on
  overlapping synthetic data can share a mistake.
- Verify shows both structures side by side when the engines differ, with nothing preselected, and
  Confirm stays disabled until one is chosen. Choosing the other reading re-analyses that
  structure, so the properties below always describe what is on screen, and the record keeps both
  which engine read it and the provenance of the image.
- The per-atom scores are gone from the review list: they come from the same model whose overall
  score ran backwards, and two decimals beside an atom read as a calibrated probability.
- `tools/measure_consensus.py` scores each tier against known answers and writes a committed
  report, so the signal that replaced an unmeasured one does not stay unmeasured itself.
- **Measured 2026-12-03, with both engines actually loaded.** On 16 clean renders every one of the
  12 `agreed` readings was exactly right and both of the set's failures landed in `single`. On
  five journal figures, scored against ground truth written down the same day: `agreed` 2/2,
  `disagreed` 1/2, `single` 1/1. The model's own score, with ground truth attached for the first
  time, overlapped completely on the real figures — correct readings 0.301–0.740, the wrong one
  0.579.
- **MolNexTR is a second opinion, not a fallback.** On neither set did it read a molecule
  correctly that MolScribe got wrong. On one figure both engines were wrong in different ways and
  the tier still said `disagreed`, which is the case a second engine cannot fix and a single
  model's score never flags.
- A MolNexTR reading carries no atom-level geometry, established against the real checkpoint: its
  per-atom scores index the decoder's graph nodes while the molfile it writes carries SMILES
  ordering, and nothing maps between them. The alignment check rejects the pair and the geometry
  is withheld rather than shown against the wrong atoms.
- Ground truth for the paper figures is written down (`docs/ocsr-ground-truth.csv`) with the basis
  for each row beside it. The Markush figure is deliberately left unscored — it has no single
  correct answer, which is also why the comparability gate excludes it from the vote.

**Structural alerts** (replaces v1's "Toxicity" panel)
- PAINS A/B/C, Brenk and NIH from RDKit's FilterCatalog, matched on the standardised parent. The
  ChEMBL in-house sets are excluded: their provenance cannot be shown to the user.
- Each alert carries its set, the authors' own scope sentence and the full citation. No severity,
  no aggregate score, no pass/fail — aspirin matches `phenol_ester` and paracetamol matches
  `hydroquinone`, so a match has to read as "check the context".
- `alerts_screened` distinguishes "screened, nothing found" from "not screened" (wildcard atoms).

**PDF report** (v1 panel 5)
- Rendered on device via expo-print, shared through the system sheet. Uses the *light* depiction:
  the dark-theme SVG has light strokes and is close to invisible on paper. Verified end to end by
  pulling the generated file off the simulator — inline SVG does render in WKWebView.
- The report repeats the caveats that are on screen, because it will be read detached from the app.

**Similarity and chemical space** (v1 step 4, re-engineered)
- v1 refit t-SNE on the training set *plus the query* for every request. t-SNE has no out-of-sample
  transform, so that recomputes the entire map each time: the same molecule lands somewhere
  different on every run and positions cannot be compared. The embedding is now fitted **once**
  offline (`tools/build_reference.py`) and persisted with its neighbour index; queries are
  projected through that fixed model. A regression test asserts the same molecule always lands in
  the same place.
- Reference set: ~2,200 approved drugs from ChEMBL 37, reduced to the largest organic fragment and
  **neutralised**. Without neutralisation a sodium salt keeps its own InChIKey, so the same drug
  appears twice in the set and the neighbour list reports it as 0.72 similar to itself.
- Tanimoto on ECFP4 (2048 bits), reported together with the fingerprint, the measure and what the
  match was computed on — a similarity value without its fingerprint is not reproducible.
- The map draws 2,200 points as a single SVG path; separate circles would be 2,200 native views.
  No axes and no grid: t-SNE coordinates have no units, so axes would invite reading quantities
  that do not exist.
- The client caches the reference cloud and discards it when the server reports a different build,
  because a projection plotted on an older cloud is in the wrong coordinate system.
- The generated set is not in version control: it derives from ChEMBL (CC BY-SA 3.0) while this
  repository is MIT. `python tools/build_reference.py` is a deployment step.

**Production**
- MIT licence added, with a note that bundled filter definitions, model weights and any reference
  dataset keep their own terms.
- Bundle identifier `com.istanbulmedchem.mol2drug`.
- App icon, adaptive icon, monochrome icon and splash, generated by `tools/make_icons.py` so the
  marks stay reproducible.
- Privacy notice screen, written against the code: images are held in memory for one request and
  never written to disk or logged; molecules stay on the device; the limiter holds an IP for 60 s;
  no account, no analytics. Items that cannot be derived from the code (operator name, hosting
  region, effective date) are marked TODO rather than invented.
- Library records carry a schema version, so a molecule saved before alert screening says so
  instead of claiming it was screened and clean.
- `.npmrc` pins `legacy-peer-deps`: expo-router's web-only radix dependency demands react 19.3.1
  while SDK 58 pins 19.3.0, which otherwise blocks every install.
- Jest set up for the app (none existed), with the report builder covered.

**Fixes found while building**
- **The PDF report printed its warnings in English while the screen printed them in Turkish.**
  Found by exporting a real report from the simulator and reading it. The screen translates an
  issue by its code; the report printed `issue.message`, which is whatever sentence the server
  sent. The report is the copy that leaves the app, so it is the one that most needed to be
  readable. It now uses the app's own translator rather than a second implementation.
- **The recognition service sent the app English prose and the app showed it verbatim** under a
  translated label — "Yapı tanıma servisi notu: molfile_atom_order_unverified: atom-level
  highlighting disabled". The service now emits `token` or `token:payload` only and the sentences
  live in the app's string tables. A token this build does not know is still shown, in English,
  rather than swallowed.
- **A claim of "16/16 on clean renders" in the consensus doc was never true** — §1 of the same
  document reports two incorrect readings on that very set, three screens further up. The real
  figure, measured with both engines, is 14/16. Corrected in the doc and in the harness docstring.
- **Six of seven saved molecules could not be opened at all.** Tapping one in the library gave
  "Cannot read property 'map' of undefined" at `r.rules.map()`. `toRecord` finished with
  `JSON.parse(result_json) as MoleculeAnalysisResult`, and that cast is a compile-time claim with
  no runtime effect: a record holds whatever the build that saved it wrote, and `rules` was added
  after most of them. Lists are now filled in `hydrate()` on the way out of the database, which
  covers the next field added as well as this one.
- **The property grid printed "undefined" and "undefined / NaN" as if they were measurements.**
  Found by reading the screen the crash fix had just restored. `${p.fraction_csp3}` on a missing
  field is the string "undefined", and the compiler cannot object — interpolating `undefined` into
  a template is legal TypeScript, which is how three fields slipped past while the hand-written
  `== null` guards on their neighbours held. Every number in the screen and the report now goes
  through one helper, and the type describes the stored record rather than the server response.
- `rules` and `alerts_screened` are deliberately left **absent** rather than filled: `[]` would say
  the rules were evaluated and none applied, and `false` would say the alert screen ran and
  declined. Both sections now branch on the field itself rather than on the record's version stamp,
  which `rules` was added without bumping. `ANALYSIS_SCHEMA_VERSION` is 3.
- **Image upload was broken end to end.** Since SDK 56 `globalThis.fetch` is expo/fetch, whose own
  source says "`uri` is not supported for React Native's FormData": a `{uri, name, type}` part is
  dropped and the request fails before leaving the device, which the app reported as "could not
  reach the server" with nothing in the server log. Uploads now go through XMLHttpRequest, React
  Native's native multipart path, where the platform streams the file from disk. Found by running
  the real flow on the simulator; every earlier check had used the SMILES endpoint.
- The photo picker no longer forces iOS's **square** crop: a wide structure drawing lost atoms at
  the edges, and the reading that followed was confidently about whatever was left.
- Haptic feedback is routed through a wrapper that cannot throw; every button triggers it, so an
  unavailable Taptic engine would otherwise disable the whole UI.
- `rotatable_bonds` now documents which definition it is: RDKit's strict count excludes amide C-N
  and conjugated cases, so aspirin is 2 here and 3 at PubChem. Veber's rule uses this same count.

- **Navigation**: `expo-router` with a native tab bar (Scan / Library / Settings) and a native stack
  per tab, so large titles, back-swipe and sheet detents come from the platform.
- **Flow**: Capture -> **Verify** -> Molecule. OCSR is ~41 % exact-match on real literature, so the
  structure is confirmed by a person before anything is saved or computed from it. SMILES correction
  is a form sheet that validates and redraws as you type.
- **Design tokens** (`theme/tokens.ts`): the audited palettes are kept, but components now name
  semantic roles (`surface.raised`, `content.secondary`, `status.warn`). Added the iOS type scale on
  the system font, a 4 pt spacing grid, 44 pt targets and tabular numerals.
- **Storage**: `expo-sqlite` library replaces the single AsyncStorage JSON blob that held every
  result, including both SVG strings, and was rewritten on every scan. Search by formula, SMILES or
  InChIKey; "delete everything" is one call, for the privacy controls.
- The theme switch now also sets the native colour scheme, so the tab bar, keyboard and alerts follow
  the app rather than the device.
- Shared pinch/pan built on the gesture-handler v3 hook API, used by both the structure and the
  source image so they can be compared at the same magnification.
- Removed the superseded v2 single-screen UI (`App.tsx`, `ScannerScreen`, `MoleculeResultCard`,
  `CorrectionModal`, `StructureView`, the two switches, `historyStore`).


## 2.2.1 — correctness fixes (2026-11-30)
First run of the real MolScribe model and of the app on a device/simulator; both were unverified in
2.2.0. Everything below was reproduced before it was changed, and each has a regression test
(backend 25 to 35 tests, OCSR service 12 to 14).

**Scientific integrity**
- Defined E/Z double bonds were reported `UNDEFINED_STEREO`. Parsing with `sanitize=False` leaves
  bond stereo unperceived, so every drawn-and-defined double bond was flagged; `AssignStereochemistry`
  now runs after sanitisation. Reproduced end to end on crotonic acid.
- Descriptors were reported for structures the models are not fitted for. Crippen logP, Ertl TPSA and
  QED cover H/C/N/O/F/P/S/Cl/Br/I; RDKit substitutes a catch-all constant for anything else and
  returned "logP 1.38, QED 0.62" for cisplatin. Those values and the Lipinski/Veber verdicts are now
  withheld with `UNSUPPORTED_ELEMENTS`; composition and counts stay exact. `PhysicochemicalProperties`
  model fields are now `Optional`.
- `LargestFragmentChooser(preferOrganic=True)` returns the *first* fragment when none contains carbon,
  so cisplatin's parent was ammonia (MW 17.03). Parent selection is now explicit and order-independent;
  a tie between different fragments raises `AMBIGUOUS_PARENT`.
- `RADICAL_ELECTRONS`: unpaired electrons are flagged (usually a misread hydrogen in a drawing).
- The OCSR service flattened transparency with `convert("RGB")`, the same defect R1 fixed in the API.
  A black-on-transparent aspirin PNG posted to the service returned a valence-broken structure; the
  API's own preprocessing had been masking it. Now alpha-composited onto white.
- Missing per-atom/bond OCSR scores were defaulted to `0.0`, marking unscored features as maximally
  uncertain. A missing score now stays missing.

**Security**
- The rate limiter keyed on the caller-supplied `X-API-Key` header: rotating it reset the window and
  grew the table without bound. It now keys on the TCP peer only, with a periodic sweep and a ceiling.

**UI**
- Low-confidence atoms and service notes were rendered only when some other warning existed, so they
  were invisible on an otherwise clean result. Alerts and notes are now separate blocks.
- A caller-supplied `AbortSignal` replaced the 35 s timeout instead of adding to it, leaving live
  SMILES validation with no deadline.
- Opening a history entry left the previous image on screen beside the restored result.
- Added `OCSR_NOTE`, `AtomKekulizeException`, `UNSUPPORTED_ELEMENTS`, `AMBIGUOUS_PARENT` and
  `RADICAL_ELECTRONS` strings (EN/TR).

**Build**
- `frontend/` is now the Expo project itself (SDK 58, RN 0.88, React 19.3, TypeScript 6): added
  `package.json`, `tsconfig.json`, `index.ts`. `tsc --noEmit` and `expo-doctor` are clean.

## 2.2.0
- **OCSR microservice** (`ocsr_service/`): MolScribe wrapper, device selection (auto/cpu/mps/cuda), MPS to CPU fallback, atom-order alignment guard, Dockerfile, `run_mac.sh`, compose file. 12 stub-model tests. Real-model behaviour unverified.
- **Light/Dark theme** with a header switch (LIGHT | DARK) sharing one component with EN | TR; persisted; contrast-checked palettes. Dark-mode rose fixed (was 4.3:1 on surfaces).
- API returns `svg_light` alongside `svg`; client falls back to recolouring for cached v2.1 results.
- **Hardening:** `REQUIRE_API_KEY` (fail closed), per-client rate limiting with 429/Retry-After, OCSR service warnings surfaced as info issues.
- Tests: 21 to 25 (backend), plus 12 (service).

## 2.1.0
- Project renamed to **Mol2Drug**. English default UI with EN/TR switch. Language-neutral errors. Dockerfile, `.env.example`, `app.json`, `App.tsx`.

## 2.0.0
- Rebuilt backend with structured RDKit diagnostics, descriptor gating, image hardening, 21 tests.
- Rebuilt frontend with 2D structure view, live-validating editor, accessibility fixes.
