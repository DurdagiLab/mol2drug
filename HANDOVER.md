# Mol2Drug — handover and TODO

**Read this file first.** It is written so that a new session with no memory of the project — a new
chat, a different machine, a different account — can set up, verify, and carry on without losing
anything. Last updated 2026-12-02. Plan for the target/ADMET/docking layers: `docs/DISCOVERY-PIPELINE.md`.

> **Resuming in a fresh session?** Do this, in order, before writing any code:
> 1. Read this whole file, then `docs/ROADMAP.md` (the plan and its reasoning) and
>    `docs/Mol2Drug_SPEC.md` (what v2 fixed and still cannot do).
> 2. `git log --oneline` — the commit messages carry the reasoning for each change.
> 3. Run the checks in §4. If they do not pass, fix that before anything else.
> 4. Pick up at §8, in the order given, and ask the owner before changing anything in §7.
>
> The owner cannot see your tool output. Report what was actually verified, not what should work.

If you change the project, update this file in the same commit. It is the single source of truth
for "where are we and what is next".

---

## 0. Resume here — 2026-12-03

Phase 3 is **done and measured**. The MolNexTR checkpoint came down and verified, both engines run
on MPS, the agreement tier has been measured against known answers on both sets, and the
disagreement path has been walked in the app with two real models. Working tree clean, every test
green (backend 148, OCSR service 59, app 33, `tsc` clean).

What that run established, beyond "it works":

- **The tier separates.** On 16 clean renders, 12/12 `agreed` readings were exactly right and both
  of the set's failures landed in `single`. On 5 scored journal figures: `agreed` 2/2,
  `disagreed` 1/2, `single` 1/1.
- **MolNexTR is a second opinion, not a fallback.** On neither set did it read a molecule
  correctly that MolScribe got wrong. Its value is disagreement. Do not present it as a backup.
- **A MolNexTR reading carries no geometry.** Its per-atom scores index the decoder's graph nodes;
  the molfile it writes carries SMILES ordering; nothing maps between them. `molfile_aligned`
  rejects the pair on every image and the geometry is withheld, which is correct. The reasoning is
  in `ocsr_service/app/contract.py` — read it before trying to "fix" the rejection.
- **On one figure both engines were wrong, in different ways,** and the tier still said
  `disagreed`. That is the case a second engine cannot fix and a model's own score never flags.

**The one thing waiting on the owner:** `docs/ocsr-ground-truth.csv` has five rows and
`confirmed_by_owner` is `no` on all of them. One (`11.19.05`) stands on its own — built
independently with RDKit from the sequence the figure labels, matched by InChIKey. **The other
four were read off the drawings by eye.** Every number in §4 of the consensus doc moves if one of
them is wrong, so a chemist has to sign them off before they are quoted anywhere.

### Next

**Ask the owner which work item comes next.** Four were put to him on 2026-12-02 and none chosen;
one of them (ground truth) is now drafted and awaiting his check rather than open.

1. **Server hardening (§8.1)** — recommended, and what the plan itself says to do first. The OCSR
   service has no authentication at all; also a readiness endpoint, and the `mode` parameter that
   is accepted and ignored.
2. **Accessibility pass (§8.2)** — Dynamic Type at the largest size, VoiceOver, Reduce Motion,
   contrast against the new token layer.
3. **ChEMBL target prediction (§8.4b)** — the largest item; reference data is already local.
4. **DECIMER for hand drawings (§8.3)** — the app offers a "Pencil sketch" mode that currently
   runs two models outside their training distribution. This is the app's actual promise.

### Driving the simulator

**macOS Accessibility has been lost again** (2026-12-03, mid-session, right after a
`simctl terminate` + deep-link relaunch — it had been working for hours before that). Every
application reports zero windows, Finder and Terminal included, so no synthetic tap or scroll
lands. Screenshots and deep links still work. The owner re-grants it at System Settings → Privacy
& Security → Accessibility. **Count windows for two or three unrelated applications before
blaming the app** — all of them reporting zero means the permission, not the simulator (§5). That
it has now gone twice in two days suggests something on this machine revokes it; worth watching
rather than assuming it will stay granted.

One check is waiting on that permission: the recognition-service note rendered **on screen** in
Turkish. The note itself was confirmed to arrive — a real scan through the API with
`OCSR_ENGINES=molnextr,molscribe` returned `issue OCSR_NOTE: molfile_atom_order_unverified` — and
both ends are unit-tested, with the app-side test calling the same `ocsrNoteText` the screen
calls. What has not been seen is the pixel.

Two traps hit again on 2026-12-03, both already in §5: a `ScrollView` ignores a two-point drag
(use `tools/sim-scroll.sh`, which moves in ~12 steps), and starting a drag on the structure view
or the chemical-space map raises that component's own gesture — a Copy menu — instead of
scrolling. Start the drag on inert text.

### Services left running

OCSR on :9000 with **both** engines, the API on :8000, Metro on :8081, simulator booted in Turkish
with the dark theme. None survive a reboot; §4 has the commands.

- Owner: Cem Uguz (cem.uguz@bau.edu.tr), Bahçeşehir University. Writes in Turkish; reply in Turkish.
- Repository: `/Users/uc/Mol2Drug/Mol2Drug_v2.2.0` (local git, no remote yet).
- An untouched copy of the original v2.2.0 sources is at `/Users/uc/Mol2Drug/Mol2Drug_v2.2.0.zip`.

---

## 1. What Mol2Drug is

A mobile app (iOS + Android, Expo) that reads a chemical structure from a photograph of a paper
figure or a hand drawing, asks a person to confirm it, and then reports what can be computed from
it: identifiers, physicochemical properties, drug-likeness rules, published structural alerts, and
the nearest approved drugs in chemical space. A PDF report can be exported.

Three processes: an Expo app, a FastAPI backend (RDKit), and a separate OCSR microservice running
MolScribe on the GPU.

**The product's defining constraint, which governs every decision below: it never fabricates a
number.** Structure recognition on real literature is around 41 % exact-match at the state of the
art, so a structure is confirmed by a person before anything is computed from it, and a value that
a model does not cover is reported as absent rather than approximated.

---

## 2. Governing principles

Apply these to every change. They are not style preferences; most of them exist because the
opposite was found in the code and caused a wrong number to be displayed.

1. **A missing value stays missing.** No default, no zero, no "approximately". `None` reaches the UI
   as `—` with a reason. Enforced three separate times already (metal descriptors, unscored OCSR
   atoms, parent-fragment selection).
2. **Computed and predicted are different kinds of claim and must look different.** An RDKit
   descriptor is a deterministic function of the structure. A model output is an estimate with a
   domain and an error bar. They never share a visual treatment.
3. **Every model ships with a model card** — training set, size, split, metric, test score, date,
   applicability domain — reachable in one tap from the number it produced.
4. **The structure is verified before anything is computed from it.** Verification is a screen, not
   a banner.
5. **Alerts are not verdicts.** Aspirin matches a Brenk filter; paracetamol matches another. The UI
   says what matched and what that filter was derived for, and never scores a molecule's worth.
6. **Research use only.** No clinical, diagnostic or therapeutic claim anywhere.
7. **Say what was used.** A Tanimoto without its fingerprint is not reproducible; a rotatable-bond
   count without its definition is not comparable.

---

## 3. Environment setup from scratch

Everything lives in one conda env named `mol2drug`, which holds **both** Python and Node.

```bash
conda create -n mol2drug python=3.11 -y
conda activate mol2drug
conda install -y -c conda-forge nodejs=24
```

Node 24 is not optional: the system Homebrew Node is v23 and React Native 0.88 requires
`^22.13 || ^24.3 || >=26`. **Always `conda activate mol2drug` before any npm/npx command.**

### Backend

```bash
cd backend && pip install -r requirements-dev.txt
```

### OCSR service (MolScribe + MolNexTR)

Two engines read every image and their answers are compared; see `docs/OCSR-CONSENSUS.md` for why.
They share one process because they pin identical versions of the three packages that would
otherwise collide.

MolScribe's own metadata pins `torch<2.0` and `rdkit-pypi`, which conflict with everything else, so
it is installed **without dependencies** and the real ones are pinned by hand:

```bash
pip install torch torchvision huggingface_hub pandas scipy pyyaml \
            opencv-python-headless scikit-image scikit-learn tqdm
pip install --no-deps timm==0.4.12 albumentations==1.1.0 qudida==0.0.4 \
            SmilesPE==0.0.3 OpenNMT-py==2.2.0 MolScribe==1.1.1
pip install --no-deps torchtext==0.5.0          # only because onmt/__init__ imports it
pip install six sentencepiece configargparse requests
```

**`timm==0.4.12` must stay pinned.** MolScribe loads its checkpoint with `strict=False`, so a
different timm does not raise — it silently produces garbage predictions. MolNexTR pins the same
version, so adding it changed nothing here.

Then the second engine, also without dependencies (its `install_requires` names `pyonmttok` and
`pytorch-lightning`, neither of which the inference path imports):

```bash
pip install --no-deps "git+https://github.com/CYF2000127/MolNexTR@6f6502b4ed9733dba8b1ee45d2da474576683194"
pip install --only-binary=:all: pystow matplotlib   # the only two it actually needs that are missing
```

`--only-binary=:all:` matters: plain `pip install matplotlib` spent 20 minutes backtracking in this
environment before being killed.

Model weights download to `~/.cache/huggingface` on first start: MolScribe ~640 MB, MolNexTR
1.13 GB. **Set `HF_HUB_DISABLE_XET=1` if the download stalls** — the Xet transfer backend hung at
94 KB here and the classic HTTP path then ran at ~370 KB/s. `MOLSCRIBE_CKPT` / `MOLNEXTR_CKPT`
override with a local path, and `OCSR_ENGINES` selects which engines run (default both; the first
listed is the reading that is shown).

### Similarity / chemical-space extras

```bash
pip install openTSNE pynndescent httpx
python tools/build_reference.py --out backend/data/reference    # ~2,200 approved drugs, a few minutes
```

The reference set is **not in git** (derived from ChEMBL, CC BY-SA 3.0, while this repo is MIT).
Without it the similarity endpoints report `available: false` and the app hides the section.

### App

```bash
conda activate mol2drug
cd frontend && npm install        # .npmrc sets legacy-peer-deps; see §5
cp .env.example .env              # EXPO_PUBLIC_API_URL
```

---

## 4. Running it

Three terminals, each with `conda activate mol2drug` first.

```bash
# 1. OCSR service (Apple Silicon GPU via MPS) — loads BOTH engines, slow on first start
cd ocsr_service && PYTORCH_ENABLE_MPS_FALLBACK=1 OCSR_DEVICE=auto \
  OCSR_ENGINES=molscribe,molnextr \
  python -m uvicorn app.main:app --host 127.0.0.1 --port 9000

# 2. API  — note --env-file: the app does NOT read .env by itself
cd backend && python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --env-file .env

# 3. App
cd frontend && npx expo start --ios
```

Health checks: `curl localhost:8000/health` → `{"ocsr":"service"}`, and
`curl localhost:9000/health` → `{"status":"ok", ...}`. That status is `ok` only when **every**
configured engine loaded; `degraded` means one did not and `unavailable` lists it. Do not read past
a `degraded` — every reading then comes back as tier `single`, which looks like a problem with the
image rather than with the deployment.

`backend/.env` must contain `OCSR_SERVICE_URL=http://localhost:9000/ocsr`.

### Checks that must pass before any commit

```bash
cd backend       && python -m pytest -q      # 147 tests
cd ocsr_service  && python -m pytest -q -p no:cacheprovider   # 58 tests
cd frontend      && npx tsc --noEmit && npx jest && npx expo-doctor   # 9 tests, 20/20 checks
```

---

## 5. Dev-loop traps

Each of these cost more than an hour, and each one looks like an application bug.

1. **Never run `screencapture`.** Its Screen Recording consent dialog sits on top of the Simulator
   and swallows every click, and `xcrun simctl io screenshot` cannot see it because that reads the
   device framebuffer rather than the screen. Use simctl for screenshots, always.
2. **Never run `watchman watch-del-all` while Metro is running.** Metro does not re-register the
   watch, so edits stop reaching the device and you end up debugging code that is not running.
   Restart Metro to recover. Symptom: no new `iOS Bundled …` line in the Metro log after an edit.
3. **The Simulator window can disappear while the device stays booted** — screenshots keep working,
   taps go nowhere. Check with
   `osascript -e 'tell application "System Events" to tell process "Simulator" to get count of windows'`.
   Recover from the Simulator's `Window` menu.
4. **Restart the FastAPI server after backend edits.** It runs without `--reload`.
5. **Editing a file resets app state** through Fast Refresh. When driving a multi-step UI flow,
   make no edits in the middle of it.
6. `.npmrc` must keep `legacy-peer-deps=true`: expo-router pulls a web-only `@radix-ui` package that
   declares a strict peer on react 19.3.1 while SDK 58 pins 19.3.0, and npm otherwise refuses every
   install.

### Driving the simulator

A helper script was written at `<scratchpad>/sim.sh`; the scratchpad is wiped between sessions, so
recreate it. It needs `brew install cliclick` and macOS Accessibility permission for the terminal.

- `cliclick` posts the events; `System Events … click at` fails with error -25204.
- **Activate the Simulator immediately before every tap** (`osascript -e 'tell application
  "Simulator" to activate'`) and use a **200 ms** press — `m: dd: w:200 du:`. 90 ms was unreliable
  on iPhone 16 / SDK 58 and reads exactly like a dead button.
- Coordinate mapping: 9 pt bezel left and right, **the window's bottom edge is flush with the
  device screen**, and all remaining height is chrome above it. Getting this wrong by ~10 pt still
  hits a 44 pt list row but misses a 38 pt segmented control, which reads as "the button is broken".
- Photo picker: tap thumbnails with a *short* click (`c:`); a long press opens a preview instead.
- **The simulator cannot see the Mac's filesystem.** A folder of test figures is invisible to the
  app until it is copied in: `tools/push_to_simulator.sh <folder>` puts images into the photo
  library, which is the only route `simctl` offers. The Files app cannot be populated this way —
  its file provider indexes its own storage and ignores anything dropped in from outside — so the
  Files picker has to be tested on a real device.
- **Native controls do not respond to synthetic clicks** — the `NativeTabs` tab bar and every
  `Segmented` (theme, language, Read structure / Source image). Every React Native control does.
  This is not a product bug: the user operates them with a real finger. Do not spend time on it;
  ask the user to tap when a segment has to be changed.
- **Navigate with a deep link instead**, which does work and is how to reach a tab:
  `xcrun simctl openurl booted "exp://127.0.0.1:8081/--/scan"`. The app's own `mol2drug://` scheme
  is not registered under Expo Go. `xcrun simctl terminate booted host.exp.Exponent` followed by
  that link gives a clean app with in-memory state cleared, and is the only way out of a stuck
  native sheet — the share sheet's markup view ignores its own Done button under synthetic clicks.
- Swipe to scroll from a **non-interactive** spot. Starting a swipe on the structure view triggers
  its pinch/long-press gesture and raises a Copy menu instead of scrolling.
- To check a generated PDF, take it from Expo Go's container rather than the share sheet:
  `ls -t "$(xcrun simctl get_app_container booted host.exp.Exponent data)/Library/Caches/Print/"*.pdf | head -1`
- To exercise a path that needs server state you cannot produce on demand (the engines
  disagreeing, say), run the **real** service with stub engines injected — `create_app([Stub,
  Stub])`, the same seam the unit tests use — on a spare port, and point `OCSR_SERVICE_URL` at it.
  The contract code under test stays real; only the models are faked.

---

## 6. Current state

214 tests: backend 147, OCSR service 58, app 9. Chemical output is cross-checked against
PubChem — see `docs/VALIDATION.md` for what has been measured and what it does not establish; the
recognition step and the agreement signal are in `docs/OCSR-CONSENSUS.md`.

### Verified working, end to end, on the simulator

Photograph → OCSR → **Verify** → confirm → saved to SQLite → molecule screen with properties,
drug-likeness, structural alerts and similarity → PDF export, every step driven by real taps on the
simulator. The export was confirmed by tapping the button and seeing the system share sheet with
the PDF; the file was pulled off the device and read. Checked against the real MolScribe model:
aspirin, ibuprofen (with stereocentre), caffeine, crotonic acid and a transparent PNG all read
correctly in ~2.5 s per image. Both languages and both themes were exercised, and the Turkish PDF
renders its diacritics correctly.

### Done

**Backend**
- RDKit validation with structured, atom-level diagnostics; descriptors withheld outside the fitted
  element domain; explicit, order-independent parent-fragment selection; stereo perception.
- Structural alerts: PAINS A/B/C, Brenk, NIH from RDKit's FilterCatalog, with catalogue, the
  authors' scope sentence and the full citation. `alerts_screened` separates "screened, nothing
  found" from "not screened".
- Similarity and chemical space: fitted once offline, out-of-sample projection, Tanimoto on ECFP4,
  neutralised parent matching.
- In-memory rate limiting keyed on the peer IP; optional `X-API-Key`; fail-closed startup.

**OCSR service** — MolScribe on MPS with CPU fallback, atom-order alignment guard, alpha flattening.

**App** — expo-router with native tabs and a native stack per tab; design tokens over the audited
palettes; iOS type scale; SQLite library with schema versioning; Capture → Verify → Molecule;
shared pinch/pan; SMILES sheet with live validation; settings; privacy notice; PDF report; app
icons and splash; EN/TR.

### The audit fixes (v2.2.1) and why they matter

All reproduced before being changed, all covered by regression tests. The recurring defect class
was **an unparameterised or missing value silently replaced by a plausible-looking number**:

- Defined E/Z double bonds reported as undefined stereo (`AssignStereochemistry` was never called).
- Crippen logP / TPSA / QED reported for metals, where RDKit substitutes a catch-all constant —
  cisplatin came back as "logP 1.38, QED 0.62".
- `LargestFragmentChooser(preferOrganic=True)` returns the *first* fragment when none contains
  carbon, so cisplatin's parent was ammonia (MW 17.03).
- The OCSR service flattened transparency with `convert("RGB")`, turning black-on-transparent
  drawings into an all-black frame.
- Missing per-atom OCSR scores defaulted to 0.0.
- The rate limiter keyed on the caller-controlled `X-API-Key` header.
- **Image upload never worked.** Since SDK 56 `globalThis.fetch` is expo/fetch, whose source states
  "`uri` is not supported for React Native's FormData". Uploads now use XMLHttpRequest.
- The photo picker forced iOS's square crop, silently clipping atoms off wide structures.
- **A photograph with no chemistry in it was reported as a valid structure.** The recognition model
  always answers; given a photo of leaves it returned a cloud of lone `[2HH]` fragments, which
  sanitises cleanly, so the app showed "Valid structure (RDKit)" and computed descriptors for one
  stray atom. There is now a plausibility gate on model readings (`IMPLAUSIBLE_READING`): more than
  6 fragments, a parent with fewer than 3 heavy atoms, or the main structure appearing twice. Real
  salts, hydrates and cisplatin pass; manual SMILES entry is never gated, which is also the way out
  if a reading is refused unfairly. A structure the server calls unusable can no longer be
  confirmed and saved — correcting it becomes the primary action.

---

## 7. Decisions already taken

Do not revisit these without asking the owner.

| Decision | Choice | Date |
|---|---|---|
| Platforms | iOS + Android; web deferred, not designed out | 2026-11-30 |
| Docking (old steps 6–7) | Last phase, on AutoDock Vina 1.2.7 (Apache-2.0; smina/gnina are GPL via OpenBabel) | 2026-11-30 |
| Identity | Anonymous per-device id + server quota; no accounts | 2026-11-30 |
| Bundle id | `com.istanbulmedchem.mol2drug` (reverse DNS of the owner's domain) | 2026-11-30 |
| Licence | MIT; update the copyright holder to the publishing entity before release | 2026-11-30 |
| Reference set | Public set now (ChEMBL approved drugs), the owner's training data added later | 2026-11-30 |
| Hosting | The owner has their own server | 2026-11-30 |
| Store accounts | Not yet created; code and config proceed without them | 2026-11-30 |
| Disease list | Only diseases with a real model appear in the UI — 16 "coming soon" names are a credibility and store-review risk | 2026-11-30 |

Also settled by measurement, with the reasoning in `docs/ROADMAP.md`:

- **Cross-model agreement replaces the uncalibrated confidence score.** MolScribe's raw score sits
  at 0.87–0.88 even for perfectly read structures, so it does not separate right from wrong.
  Published agreement operating points: ≥2 engines → precision ≈ 0.89 at 82 % coverage; ≥3 → ≈ 0.985.
- **DECIMER must never be imported into the torch process** — it sets `CUDA_VISIBLE_DEVICES` at
  import and pins TensorFlow versions that drag numpy, OpenCV and protobuf backwards. Own container.
- **MolNexTR before DECIMER**: PyTorch, Apache-2.0, scores at MolScribe's level, same runtime.

---

## 8. TODO

Ordered within each phase. `[ ]` not started, `[~]` partly done. Owner's stated priority order is
8.1 → 8.2 → 8.3.

### 8.1 Production hardening (do first — the server is about to be exposed)

- [x] Anonymous device identity: 32 random bytes generated on the device, kept in the keychain,
      sent as `X-Device-Id`. The server stores only a peppered hash. **Decided: the id is the
      credential**, not a short-lived token — there is no personal data behind it and the worst a
      stolen id achieves is spending someone's allowance.
- [x] Server-side quota per device, persisted in SQLite (`backend/app/identity.py`). Only
      `/scan` is gated; SMILES entry and everything computed from it stay available when the
      allowance is spent. Rows hold (peppered hash, UTC date, count) and are purged after two days.
      `X-Quota-Limit` / `X-Quota-Remaining` on success; 429 plus `X-Mol2Drug-Error:
      QUOTA_DAILY_EXCEEDED` when spent, which is how the client tells it apart from rate limiting.
      Fails closed: `REQUIRE_DEVICE_ID=1` without `DEVICE_HASH_PEPPER` refuses to start.
- [ ] iOS App Attest / Android Play Integrity. Until this exists a client can discard its id and
      get a fresh allowance, so the quota is a cost control rather than a security boundary. The
      `register`/consume split in identity.py is shaped for attestation to slot in.
- [ ] Enforce rate limits at the reverse proxy as well; the in-memory limiter does not survive
      multiple workers.
- [ ] **The OCSR service has no authentication at all.** Bind it to the internal network and keep it
      off the public interface.
- [ ] The OCSR service accepts a `mode` parameter and ignores it — use it or remove it.
- [ ] Readiness endpoint for the OCSR service that reports whether the model finished loading
      (startup takes minutes on first run while weights download).
- [ ] Deployment to the owner's server: Docker or systemd units, HTTPS with a reverse proxy,
      certificates, restart policy, log rotation.
- [ ] Reference-set build as a deployment step; document rebuild cadence.
- [ ] Production `.env` and secret handling; confirm `API_KEY`/`REQUIRE_API_KEY` posture.
- [ ] Verify no request payloads reach the logs (currently true; keep it true).
- [ ] Error monitoring — decide whether to add Sentry, weighing it against the privacy notice's
      "no analytics, no crash-reporting SDK" claim. **If one is added, the notice must change.**
- [ ] CI: run pytest, jest, `tsc --noEmit` and `expo-doctor` on every push.
- [ ] EAS build profiles (development / preview / production); `buildNumber` and `versionCode`
      automation.
- [ ] Crash-free launch check on a physical device; Android emulator pass (adaptive icon, edge-to-edge).
- [ ] Offline behaviour: detect no connectivity and say so, instead of a generic failure.
- [ ] Performance with large camera images on an older device (memory, decode time).

### 8.2 Finish phase 1 (app foundations)

- [ ] The pencil-sketch mode has **never been tested on a real hand drawing** — there are none.
      It applies `autocontrast(cutoff=2)` in the API and measurably changes what the model sees
      (on one journal figure it produced a different structure; on another the score moved from
      0.674 to 0.886), so it is not a no-op and is not validated either. The OCSR service also
      accepts `mode` and ignores it; MolScribe has no hand-drawn model. DECIMER does, which is the
      real payoff and belongs with §8.3.
- [ ] Decide whether to add a structure editor. "Pencil sketch" was read by the owner as "draw a
      molecule here", so users will read it that way too. The labels now say otherwise, but the
      underlying question — should a user be able to draw a structure rather than type SMILES —
      is open and is a substantial feature.

- [ ] Dynamic Type: verify every screen at the largest accessibility size; fix layouts that break.
- [ ] VoiceOver: labels on every control, sensible reading order and grouping, results announced.
- [ ] Reduce Motion support.
- [ ] Re-run a contrast check against the new token layer (v2.2 had a script; recreate it).
- [ ] Free-form crop step using `expo-image-manipulator`'s contextual API, showing what is removed.
      This replaces the square crop that was disabled.
- [ ] Confirm the Files picker end to end on a device. The picker opens and navigates correctly,
      but the simulator's file provider will not index a file dropped into its storage directory,
      so the pick-and-upload path has only been verified through Photos.
- [ ] PDF as a source: a paper is usually a PDF, not a cropped image. Needs page rendering and
      structure detection on the page, so it belongs with the multi-structure work in §8.3.
- [ ] Library: edit title and note, delete a record, sort and filter.
- [ ] Library: show a thumbnail of the source image on each row.
- [ ] Loading skeletons on the molecule screen; a real error state with a retry.
- [ ] Visible confirmation when a value is copied (currently only haptic).
- [ ] Check EN/TR key parity with a script; have a native speaker review the Turkish (owner task —
      the current Turkish was written by Claude).
- [ ] Test deep links against the registered `mol2drug` scheme.
- [ ] Remove the unused `useStyles` helper in `theme/ThemeContext.tsx`.
- [ ] Add component tests; only the report builder is covered today.

### 8.3 OCSR consensus (phase 3) — **built; see `docs/OCSR-CONSENSUS.md`**

- [x] MolNexTR added as a second engine in the same service. It pins the *same*
      `timm==0.4.12` / `albumentations==1.1.0` / `OpenNMT-py==2.2.0` as MolScribe, which is why
      there is one container and not two. Apache-2.0 code; weights Apache-2.0 on HuggingFace
      (CC BY 4.0 on the Zenodo mirror). Installed from a pinned commit: the project has no
      release, and weights and code must move together.
- [x] Agreement gate on **stereochemistry-preserving InChIKeys** (`ocsr_service/app/consensus.py`).
      Validity filter: must parse, no dummy atoms, ≥4 heavy atoms, reject four-or-more identical
      fragments. Without the dummy-atom filter engines agree readily on R-group garbage — the
      paper-figure set has one such image and it is correctly excluded.
      **The heavy-atom floor is 4, not the 6 originally planned:** 6 would exclude acetone and
      acetic acid, which a paper can legitimately show, and this gate only decides whether a
      reading may vote.
- [x] API: `agreement` (tier, engines ran/valid) and `readings` (each engine's own answer) on the
      scan response; `read_by` says whose reading is shown. Both optional and parsed leniently, so
      a single-engine server reports "no agreement" rather than failing.
- [x] UI: the tier replaces the (never displayed, measured-useless) score; disagreements are drawn
      side by side and Confirm is disabled until one is chosen. Per-atom scores removed from the
      review list.
- [x] Provenance follows the molecule past Verify: the saved analysis shows the same comparison
      read-only, the library list flags a record that rested on a disagreement, and the **PDF
      report opens with "How this structure was obtained"** — source kind, which engine's reading
      was kept, the tier, and a citation for every engine that read the image, including the one
      whose reading was not kept. The report is read detached from the app, where nothing else
      supplies that context.
- [x] `tools/measure_consensus.py` measures tier against known answers and writes a committed
      report.
- [x] Verified in the running app on the simulator, by hand, twice: single-engine (real MolScribe,
      real paper figure) through Scan → Verify → save → PDF pulled off the device; and the
      disagreement path (both structures side by side, nothing preselected, Confirm held back,
      choosing the second reading re-analyses and updates the structure and SMILES). The second
      ran against the real service with stub engines injected, since the second model had not
      finished downloading.
- [x] **Re-walked 2026-12-03 with two real engines** on figure `11.21.02`, the one where MolScribe
      fabricates a propane fragment: the stray chain is visible in the drawn structure, the tier
      reads "Motorlar ayrıştı", both readings are drawn side by side with nothing preselected,
      choosing MolNexTR's re-analyses on the server (the stray-fragment warning disappears from
      the issue list, which is how you can tell it really re-ran), Confirm unlocks only after a
      choice, and the saved record and its PDF both carry "Seçilen: MolNexTR" with a citation for
      **both** engines including the one not kept.
- [x] **Download finished and verified** 2026-12-03: 1,134,334,833 bytes, SHA-256 matches the
      HuggingFace LFS oid. `~/models/molnextr_best.pth`.
- [x] **Measured with both engines; §4 of `docs/OCSR-CONSENSUS.md` is filled in** from a real run.
      Renders: `agreed` 12/12 right, both failures in `single`. Real figures (n = 5 scored):
      `agreed` 2/2, `disagreed` 1/2, `single` 1/1. MolNexTR read nothing correctly that MolScribe
      got wrong, on either set — it is a second opinion, **not a fallback**.
- [x] Real MolNexTR output shape confirmed against the loaded model. The keys are as the tests
      had them. **Its geometry is not usable**: the per-atom scores index the decoder's graph
      nodes while the molfile it writes carries SMILES ordering, so `contract.molfile_aligned`
      rejects the pair on every image and the geometry is withheld. Written up in
      `ocsr_service/app/contract.py` and in §4 of the consensus doc. Do not "fix" the rejection.
- [~] Ground truth for the paper figures: **written** (`docs/ocsr-ground-truth.csv`, five rows;
      the sixth figure is Markush and has no single answer), with the basis for each row recorded
      beside it. `11.19.05` stands on its own — built independently with RDKit from the sequence
      the figure labels and matched by InChIKey. **The other four were read off the drawings by
      eye and need the owner's sign-off**; `confirmed_by_owner` is `no` for every row, and every
      number in §4 moves if a row is corrected.
- [ ] DECIMER in its own container for hand-drawn structures (the only open model that handles them);
      wire `mode=hand_drawn` to it. **Neither current engine was trained on hand drawings**, so
      "Pencil sketch" currently runs two models outside their training distribution.
- [ ] Multi-structure pages: a detector (MolDetect lineage, PyTorch) rather than
      `decimer-segmentation`, which pins TensorFlow ≤2.15.1.

### 8.4 Deterministic science, remaining (phase 2)

- [ ] A labelled set of **real** images — journal figures, patent pages, phone photographs of hand
      drawings — to measure recognition on. Everything measured so far used clean RDKit renders
      (14/16), which says little about the actual use case. This is also the prerequisite for ever
      deriving a confidence threshold: the score separated correct from incorrect on that set
      (0.860–0.914 against 0.739 and 0.036) but two failures cannot calibrate anything.

- [ ] One documented standardisation path in the backend: parent selection, neutralisation for
      matching, and an explicit tautomer policy. Descriptors are currently computed on the drawn
      form; matching uses the neutralised parent. Write this down where it is enforced.
- [ ] Decide and document the tautomer policy (RDKit `TautomerEnumerator` canonical form?).
- [ ] Similarity: show neighbour structures as thumbnails, not just names.
- [ ] Similarity: link each neighbour to its ChEMBL entry.
- [ ] Chemical space: pinch/pan with the shared `Zoomable`; tap a dot to see which drug it is.
- [ ] Report: include the chemical-space map, the neighbour list and the source image.
- [ ] Alert *names* are still English identifiers (`phenol_ester`). The catalogue purpose is
      translated; decide whether the names should be too, or stay as published identifiers.

### 8.4b Target prediction, ADMET and docking — see `docs/DISCOVERY-PIPELINE.md`

Settled by reading the primary sources on 2026-12-02:

- **SwissTargetPrediction and SwissADME cannot be used.** Their terms forbid automated access,
  limit Permitted Use to private study and internal research, and forbid providing a similar
  service. No REST API exists. Scraping them is not an option either.
- **gnina is GPL** via OpenBabel, by its own README. Obligations attach to distribution and there
  is no network clause, so running it server-side as a separate process and shipping nothing is
  defensible — **but have counsel confirm before release**, and keep the adapter so Uni-Dock
  (Apache-2.0) is a swap rather than a rewrite.
- **ADMET-AI and Chemprop are both MIT.** The pretrained *weights* carry no stated licence: ask the
  authors, or retrain from TDC. Dataset terms must be settled per endpoint.

- [ ] Target prediction built from ChEMBL activities, reporting the similar known actives and their
      measured values rather than a probability.
- [ ] ADMET/toxicity endpoints via self-hosted ADMET-AI, each with a model card. DILI's card must
      state that its AUROC comes from 475 compounds.
- [ ] Async job infrastructure, then gnina docking against a chosen target. 3D conformers from
      RDKit ETKDG, not OpenBabel.

### 8.5 Prediction models (phase 4) — **blocked on the owner's files**

Needs: the trained CatBoost ensemble, the ChEMBL U251 training data, and ideally the old validation
code. The owner has them and will supply them.

- [ ] Model plug-in interface and a model-card schema (`id`, task, units, training set and size,
      split, metric, test score, date, applicability-domain method, citation).
- [ ] Model card UI: tap a predicted number, see its provenance.
- [ ] Load the CatBoost ensemble behind that interface.
- [ ] **Re-validate before any number is shown**: scaffold split (random splits on small congeneric
      sets inflate everything), y-randomisation, an explicit applicability domain, and a calibration
      check if the output is to be read as a probability. n = 145 supports very little; a 5-fold CV
      score is an optimistic estimate for *similar* compounds, not an error rate for new chemistry.
- [ ] Present nearest training neighbours **with their measured activities** as the primary evidence,
      the model estimate second, as a band rather than a point, with the AD verdict on the same card.
- [ ] Target picker listing only models that exist.
- [ ] Optional: open ADMET endpoints (hERG, Ames, DILI, LD50). Realistic ceilings from the TDC
      leaderboards — hERG AUROC ≈ 0.88, Ames ≈ 0.87, LD50 MAE ≈ 0.55 log units, DILI ≈ 0.96 on only
      475 compounds — are what belongs on the model cards. Settle the dataset licences first: TDC
      labels most sets CC BY 4.0, but for over half the upstream rights are undetermined and the
      AstraZeneca/ChEMBL-derived sets may carry share-alike terms.

### 8.6 Store release

- [ ] Fill the TODOs in `frontend/src/content/privacy.ts`: operator legal name, postal address,
      contact e-mail, hosting country, effective date.
- [ ] Host the privacy policy at a URL on istanbulmedchem.com (the stores require a public URL).
- [ ] Legal review of the privacy text against KVKK and GDPR (owner task).
- [ ] Update the `LICENSE` copyright holder to the publishing entity.
- [ ] Apple Developer Program (99 USD/year) and Google Play Console (25 USD once) — owner task.
- [ ] App Store Connect and Play Console records; age rating questionnaire; export-compliance answer
      (`ITSAppUsesNonExemptEncryption: false` is already set — confirm it is still true).
- [ ] Store listing in EN and TR: name, subtitle, description, keywords, screenshots.
- [ ] Privacy nutrition labels / Data Safety form, consistent with the privacy notice.
- [ ] Support URL and contact address.
- [ ] TestFlight internal round, then external.

### 8.7 Docking (phase 6, deferred)

Owner has receptor PDB files and ADFR `.trg` grids and will supply them.

- [ ] Async job infrastructure: queue, status endpoint, progress in the app, notification on finish.
- [ ] AutoDock Vina 1.2.7 via conda-forge (package name `vina`, **not** pip — there are no macOS
      wheels). Shell out to the binary behind one adapter so the licence surface stays at a process
      boundary.
- [ ] 3D conformer generation with RDKit ETKDG (not OpenBabel, which is GPL).
- [ ] Receptor library from the owner's targets; document preparation.
- [ ] Pose viewer.
- [ ] 2D interaction diagram: PLIP or ProteinsPlus — check the terms for a commercial mobile client.
- [ ] Docking-score model card. **A docking score is not a binding affinity** and must never be
      labelled as one; state the re-docking and screening-enrichment limits.

---

## 9. Open questions for the owner

- Native-speaker review of the Turkish strings.
- Whether to add crash reporting (changes the privacy notice).
- Which receptors to ship first, when docking starts.
- Whether the owner's training data may be shipped to the server as a second reference set, and
  under what terms.

## 10. Known tech debt

- No tests for UI components; only `services/report.ts` is covered.
- `expo-font` is installed only to satisfy `expo-symbols`' peer requirement.
- `useStyles` in `theme/ThemeContext.tsx` is unused.
- `issueText` falls back to the server's English message for issue codes with no translation.
- `docker-compose.yml` and both Dockerfiles have never been built.
- The Turkish strings were written by Claude, not a translator.

## 11. Pinned versions as of this writing

App: expo ~58.1.0 · react-native 0.88.1 · react 19.3.0 · typescript ~6.0.3 · expo-router ~58.0.33 ·
react-native-reanimated 4.7.1 with react-native-worklets 0.13.0 · react-native-gesture-handler
~3.3.0 (**hook API**: `usePanGesture`/`usePinchGesture`; `Gesture.Pan()` is the legacy path) ·
react-native-svg 15.16.0 · expo-sqlite ~58.0.18 · expo-print ~58.0.9 · expo-sharing ~58.0.24 ·
jest-expo ~58.0.16.

Python: torch 2.15.0 · MolScribe 1.1.1 · MolNexTR 1.0.0 (git `6f6502b4`, **pinned to a commit** —
no PyPI release, and weights must match the code) · timm 0.4.12 (**pinned**) · albumentations
1.1.0 · OpenNMT-py 2.2.0 · rdkit 2026.9.3 · numpy 2.4.6 · fastapi 0.165.0 · openTSNE 1.0.4 ·
pynndescent 0.7.0 · torchtext 0.5.0 · matplotlib 3.11.2 · pystow 0.10.4.

**Never write in new app code:** `@react-navigation/*` imports (expo-router dropped React Navigation
in SDK 56), `Gesture.Pan()`, `manipulateAsync`, `FileSystem.documentDirectory`, React Native's own
`SafeAreaView`, `expo-av`, `InteractionManager`, or deep imports into `react-native/Libraries/*`.
