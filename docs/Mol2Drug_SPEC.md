---
name: mol2drug-spec
description: Audit of Mol2Drug v1 (OCSR + RDKit backend, React Native client) and the v2.2 specification that fixes it
---

# Mol2Drug v2.2 — Audit and Specification

*Renamed from MolVision CADD. v2.1 added the English-default UI with an EN/TR switch (2a). v2.2 adds the OCSR microservice (2b), a light/dark theme (2c), and API hardening (2d).*

**Evidence level.** Backend defects were reproduced in a sandbox (RDKit 2026.09.2) and each has a regression test (25 backend tests and 12 OCSR-service tests, all passing; the service tests use a stub model). Frontend defects come from code reading, and the v2 frontend was syntax-checked only (esbuild). It has **not** been type-checked or run on a device or emulator.

Error classes: **S** = scientific-integrity error (wrong or fabricated result), **R** = robustness/security, **U** = UX/accessibility, **M** = maintainability.

## 1. Defects in v1

| ID | Class | Defect | Evidence | v2 fix |
|---|---|---|---|---|
| S1 | **S, critical** | Without `OCSR_SERVICE_URL`, every image returns hard-coded ibuprofen at 97 % "confidence". The intro calls this "production-ready". | Code inspection | Mock is opt-in (`OCSR_ALLOW_MOCK`), flagged `is_mock` through API and UI banner; default is HTTP 503 |
| S2 | **S, critical** | Valence violations were demoted to warnings. `CC(C)(C)(C)(C)C` (hexavalent C) is returned `is_chemically_valid=True` with MW 102.22. | Repro | `Chem.DetectChemistryProblems` → structured errors with atom indices; invalid structures get no descriptors and a highlighted depiction |
| S3 | **S, high** | Dummy atoms (`*`, R-groups) get descriptors: `c1ccccc1*` → MW 77.1 (dummy counted as 0). Markush/R-group drawings are routine in papers. | Repro | `DUMMY_ATOMS` warning; descriptors withheld |
| S4 | **S, high** | Undefined stereocentres and E/Z bonds are silently accepted. `CC(F)Cl` has an unassigned centre. This changes docking and activity. | Repro | `Chem.FindPotentialStereo` → `UNDEFINED_STEREO` with atom indices |
| S5 | **S, high** | Default confidence is invented: `payload.get("confidence", 0.85)`. Manual edits are given confidence 1.0 and the client can set arbitrary confidence. | Code inspection | `overall_confidence: Optional`, never defaulted; `null` for manual edits; the client cannot send it; UI labels the score "uncalibrated" |
| S6 | S, med | Properties are computed on the largest fragment, but SMILES/InChI/MOL on the whole mol, with no labelling. Fragment choice was by raw heavy-atom count. | Code inspection | `LargestFragmentChooser(preferOrganic=True)`; `parent_smiles` and `fragment_count` exposed |
| S7 | S, med | The `cLogP` label is wrong: `Crippen.MolLogP` is Wildman–Crippen logP, not BioByte ClogP. Lipinski HBD/HBA used `NumHDonors/NumHAcceptors`, which differ from Lipinski's N–H/O–H and N+O counts. | API docs | Renamed `crippen_logp`; `CalcNumLipinskiHBD/HBA`; added Veber and QED; TPSA documented as N/O-only |
| S8 | S, med | Atom-level highlighting would require OCSR atom indices, but the SMILES string is reordered by canonicalisation, so indices would point at wrong atoms. | Reasoning | Indices are honoured only when the service returns a `molfile`; otherwise dropped (tested) |
| R1 | **R, high** | `convert("RGB")` on transparent PNGs (ChemDraw exports) yields an all-black image, so OCSR receives nothing. | Repro (mean luminance 0.0) | Alpha-composite onto white (tested) |
| R2 | R, high | `image/heic` is allowed but Pillow cannot decode HEIC, giving a 502 on iOS camera images. | Repro | `pillow-heif`; format taken from the bytes, not the client MIME header (tested with spoofed MIME) |
| R3 | R, high | Whole upload read before the size check (memory DoS); no pixel cap (decompression bomb). | Code inspection | Chunked read with 413; `MAX_IMAGE_PIXELS` plus explicit check (tested) |
| R4 | R, med | `async def` handlers run Pillow and RDKit on the event loop. | Code inspection | `run_in_threadpool` for preprocessing and analysis; shared `httpx.AsyncClient` |
| R5 | R, med | CORS `*` with `allow_credentials=True`; no auth; upstream exception text leaked to clients (`{exc}`). | Code inspection | Explicit origins, no credentials, optional `X-API-Key` (constant-time compare, tested), generic errors with server-side logging |
| R6 | R, low | RDKit parse noise goes to stderr unbounded. | — | `rdBase.BlockLogs()` |
| U1 | **U, high** | No 2D depiction of the parsed structure beside the source image. This is the only practical defence against OCSR errors; OCSR accuracy is far from perfect (Rajan 2020). | Design | Server-rendered SVG (transparent, dark palette, problem atoms highlighted), shown with the source image |
| U2 | U, high | `CorrectionModal` swallows errors. If the request throws, the modal stays open with no message. If the SMILES is invalid it still closes and toasts "re-validated". | Code inspection | Live debounced validation, inline issues, **Apply** enabled only for valid structures |
| U3 | U, med | `Clipboard` from `react-native` is deprecated and has been removed from core in current RN; `SafeAreaView` from RN is iOS-only effective. | RN docs | `expo-clipboard`; `react-native-safe-area-context` |
| U4 | U, med | `textMuted #64748B` is 3.3–4.0:1 on the app's backgrounds (fails WCAG 2.1 SC 1.4.3 for 11 px text). Touch targets about 24 pt (HIG 44 pt, Material 48 dp). No accessibility roles or labels. | Computed | `#8A9AB3` (≥ 5.5:1); `minHeight 44`; roles and labels |
| U5 | U, med | A stale result stays visible after picking a new image; history is lost on restart, stores only a locale time string, and `localhost` is wrong on the Android emulator; no fetch timeout. | Code inspection | Result cleared on new image; AsyncStorage history with ISO timestamps; platform-aware base URL; 35 s abort |
| U6 | U, low | The `+Cl` / `+C(=O)O` chips append text to the end of the SMILES, which is chemically arbitrary. | Code inspection | Removed in favour of live depiction |
| M1 | M | No tests, no config module, magic constants, Turkish strings baked into backend messages. | — | `config.py`, 21 tests, stable issue **codes** with UI localisation (`i18n/strings.ts`) |

## 2. API contract (v2)

`POST /api/v1/molecules/scan` (multipart `file`, `mode ∈ {paper, hand_drawn}`) and `POST /api/v1/molecules/validate-smiles` (`{smiles}`) return `MoleculeAnalysisResponse` (`backend/app/schemas.py`). Status codes: 413 oversize, 415 not a decodable JPEG/PNG/WEBP/HEIF, 401 bad key, 502 OCSR failure, 503 OCSR not configured.

**OCSR service contract** (the engine never fabricates missing fields):

```json
{ "smiles": "…", "molfile": "…(optional; required for atom highlighting)",
  "confidence": 0.93,
  "atoms": [{"symbol":"C","confidence":0.99}],
  "bonds": [{"begin":0,"end":1,"confidence":0.97}] }
```

Atom and bond indices must refer to the `molfile` atom order. Features below `OCSR_LOW_CONF_THRESHOLD` (default 0.90) are surfaced and highlighted. The threshold is arbitrary until calibrated on your own data.

## 2a. Localisation (v2.1)

- Default UI language is **English**. The device locale is deliberately not consulted. An **EN | TR** segmented switch sits in the header; the choice persists in AsyncStorage (`mol2drug.lang`).
- All user-facing strings live in `frontend/src/i18n/strings.ts` (78 keys, `en` and `tr`; TypeScript enforces key parity). Placeholder parity and used-versus-defined keys were checked by script.
- The API stays language-neutral: issues carry stable `code`s and the client maps `issue.<code>` to text, falling back to the server's English message. `ApiError` carries `kind`/`status`, and the client maps `err.<status>`.
- Dates use the active locale. Chemistry terms (SMILES, InChIKey, Ro5, TPSA) stay untranslated by design.
- **Review needed:** the Turkish strings were written by Claude, not a human translator. Have a native speaker review them before store submission.

## 2b. OCSR microservice (v2.2, `ocsr_service/`)

`POST /ocsr` (multipart `file`, `mode`) wraps MolScribe (Qian 2023) and returns the contract in section 2, plus `inchikey` and `warnings`. Point the API at it with `OCSR_SERVICE_URL=http://<host>:9000/ocsr`.

- **Device:** `OCSR_DEVICE=auto|cpu|mps|cuda` (auto = CUDA > MPS > CPU). `PYTORCH_ENABLE_MPS_FALLBACK=1` is set so unsupported MPS ops run on CPU. If inference on an accelerator still raises, the service retries on a lazily built CPU model and adds `device_fallback_cpu` to `warnings`, which the app shows as an info note.
- **Concurrency:** one inference at a time (lock plus a single-slot queue), so memory is not oversubscribed.
- **Atom-level highlighting is guarded.** The molfile is attached only if it passes an element-by-element alignment check against the model's atom list (`app/contract.py`); otherwise it is withheld with a warning and highlighting is disabled instead of being wrong. Missing scores stay missing.
- **Apple Silicon:** Docker Desktop on macOS gives Linux containers no MPS access. On an M2 Max run the service natively (`run_mac.sh`, MPS with CPU fallback) and point the containerised API at `http://host.docker.internal:9000/ocsr`. The Docker image is CPU-only. For NVIDIA GPUs use a CUDA base image and a matching torch wheel.
- **Scaling:** for high traffic run the service as a separate GPU worker reachable only on the internal network. CPU inference is slower per image, so raise `OCSR_TIMEOUT_SECONDS` and consider a request queue.
- **Second opinion (not implemented):** cross-checking hard images with a second model (DECIMER, Rajan 2020/2021) is a reasonable extension: flag a disagreement in canonical SMILES as a review item.
- **Verified vs not.** Verified by stub tests: device selection, contract mapping, alignment guard, error paths, warning pass-through. **Not verified:** the real `MolScribe` import, checkpoint download, `predict_image(..., return_atoms_bonds=True, return_confidence=True)` output keys (`atom_symbol`, `endpoint_atoms`, `confidence`), and MPS behaviour. Those were taken from the MolScribe README; run one real image through and compare against `to_contract` before trusting it.

## 2c. Theme (v2.2)

- LIGHT | DARK switch in the header, built on the same `SegmentedSwitch` component as EN | TR. Default **dark**; persists (`mol2drug.theme`); the OS appearance setting is deliberately not followed.
- Two palettes (`theme/labTheme.ts`). A script checks that all text tokens reach at least 4.5:1 on all three surfaces in both modes, and that input borders reach 3:1 on the surfaces they sit on. That check found one existing failure, the dark-mode rose (4.3:1), which is fixed.
- The API returns `svg` (dark UI) and `svg_light` (light UI) so bonds stay visible on either background. Results cached by v2.1 lack `svg_light`; the client recolours the bonds as a fallback.
- The proposed standalone `ThemeSwitch` snippet was not used as written: its targets are about 24 pt (below 44 pt), `accessibilityRole="switch"` on a container of two buttons is wrong semantics for a two-option choice, and its label was hard-coded English. The shared component uses radio-group semantics, 44 pt targets and localised labels (LIGHT/DARK, AÇIK/KOYU).

## 2d. API hardening (v2.2)

- `REQUIRE_API_KEY=1` makes the server refuse to start without `API_KEY` (fail closed).
- In-memory sliding-window rate limit per client (API key, else TCP peer IP): `RATE_LIMIT_PER_MIN` on `/scan` (default 30), 4x on `/validate-smiles`; HTTP 429 with `Retry-After`. It is per process and lost on restart, and `X-Forwarded-For` is not trusted: enforce limits at the reverse proxy as well.
- This is still **not user authentication**. A key shipped in a mobile binary can be extracted. Real per-user auth (accounts or attestation) remains open.

## 3. Incomplete / unverified items

1. **The OCSR service exists but has never run a real model** (section 2b). `/scan` returns 503 unless `OCSR_SERVICE_URL` is set or demo mode is enabled.
2. **Scores are not calibrated.** Neural scores are typically over-confident (Guo 2017). Before the UI presents any score as "trust", measure reliability on a held-out set of your own paper and hand-drawn images (ECE, reliability diagram). Until then the UI shows the raw score and says it is uncalibrated.
3. **Not handled:** Markush/abbreviation expansion (Ph, Boc), tautomer/protonation-state enumeration (descriptors are for the neutral drawn form), multi-molecule images (the pipeline assumes one structure per image), per-user authentication (see 2d).
4. **Frontend** is unrun: it was syntax-checked and name-resolution-checked only (no React Native type definitions or device). It has not been assembled from the Expo template or tested end to end.
5. **Docker images** (`backend/Dockerfile`, `ocsr_service/Dockerfile`, `docker-compose.yml`) have not been built.
6. **Turkish translations** were not reviewed by a native speaker.
7. **Placeholder identifier** `com.mol2drug.app` has not been replaced with a bundle/package id you own.
8. **Store assets missing:** no app icon, no splash image, no privacy policy (required by the App Store and Google Play because images are uploaded to the server).
9. **No software licence** has been selected.

## 4. References

- Lipinski CA et al. *Adv Drug Deliv Rev* 1997, 23, 3–25 (Ro5).
- Veber DF et al. *J Med Chem* 2002, 45, 2615–2623 (RotB ≤ 10, TPSA ≤ 140).
- Wildman SA, Crippen GM. *J Chem Inf Comput Sci* 1999, 39, 868–873 (Crippen logP).
- Ertl P, Rohde B, Selzer P. *J Med Chem* 2000, 43, 3714–3717 (TPSA).
- Bickerton GR et al. *Nat Chem* 2012, 4, 90–98 (QED).
- Qian Y et al. *J Chem Inf Model* 2023, 63, 1925–1934 (MolScribe).
- Rajan K, Zielesny A, Steinbeck C. *J Cheminform* 2020, 12, 60 (OCSR tool review); *J Cheminform* 2020, 12, 68 (DECIMER); *J Cheminform* 2021, 13, 61 (DECIMER 1.0).
- Guo C et al. *ICML* 2017 (PMLR 70:1321–1330), calibration of neural networks.
- W3C WCAG 2.1 SC 1.4.3; Apple HIG (44 pt targets); Material Design (48 dp).
