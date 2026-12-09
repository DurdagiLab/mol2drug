# Mol2Drug
**The model is still under development.**

**Resuming work, or new to the project? Read [HANDOVER.md](HANDOVER.md) first** — setup,
how to run, current state, decisions taken, and the complete TODO list.

Image or SMILES → validated structure, 2D depiction, and CADD descriptors. UI: English (default) and Turkish; dark (default) and light theme.

```
backend/        FastAPI + RDKit API (54 tests)
ocsr_service/   MolScribe OCSR microservice (14 tests; the real model has been run, ~2.5 s/image on MPS)
frontend/       Expo app (expo-router, src/app/ routes, SQLite library; 9 tests)
docs/           Mol2Drug_SPEC.md (audit, contracts, limits) and ROADMAP.md (v3 plan)
HANDOVER.md     state, setup, dev-loop traps and the full TODO list
tools/          build_reference.py, validate_chemistry.py, make_icons.py, push_to_simulator.sh
docker-compose.yml   CPU-only stack (untested)
```

## 1. OCSR service

On Apple Silicon (MPS with CPU fallback; Docker cannot use MPS):
```bash
cd ocsr_service && ./run_mac.sh          # serves http://localhost:9000, first start downloads weights
```
Docker (CPU only): `docker build -t mol2drug-ocsr ocsr_service` — never built; see HANDOVER.md.

## 2. API
```bash
cd backend
pip install -r requirements-dev.txt && pytest -q
cp .env.example .env     # set OCSR_SERVICE_URL=http://localhost:9000/ocsr, API_KEY, REQUIRE_API_KEY=1
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
Similarity search and the chemical-space map need a reference set, built once:
```bash
python tools/build_reference.py --out backend/data/reference   # ~2,200 approved drugs from ChEMBL
```
Without it those endpoints report `available: false` and the app hides the section rather than
showing an empty one. The set is not in version control: it is derived from ChEMBL (CC BY-SA 3.0)
while this repository is MIT, and it is a deployment artefact rather than source.

Without `OCSR_SERVICE_URL` and without the demo flag, `/scan` returns 503 by design. If the API runs in Docker and the OCSR service runs natively on the Mac, use `OCSR_SERVICE_URL=http://host.docker.internal:9000/ocsr`.

## 3. App

`frontend/` **is** the Expo project (SDK 58, RN 0.88, React 19.3, TypeScript 6). Node 24 is required;
it is installed inside the `mol2drug` conda env, so activate that first.

```bash
conda activate mol2drug
cd frontend
npm install
cp .env.example .env     # EXPO_PUBLIC_API_URL; must be https:// for store builds
npx expo start --ios     # or --android
```
Routing is file-based (`expo-router`, routes in `src/app/`). Tabs: Scan, Library, Settings.
The flow is Capture -> **Verify** -> Molecule: nothing is saved or analysed until a person confirms
the structure. `npx tsc --noEmit` and `npx expo-doctor` must both be clean before a commit.

Note: `expo-camera` does not run on the iOS simulator, so camera capture needs a physical device
(Expo Go on device is enough; no development build required).

## Incomplete / unverified items
Tracked in full, with the rest of the plan, in [HANDOVER.md](HANDOVER.md) §8. The ones that would
stop a release today:

- Camera capture is untested: the simulator has no camera, so this needs a physical device.
- The OCSR service has no authentication; it must not be exposed outside the internal network.
- There is no per-user authentication or persistent quota yet — only a per-process, per-IP limiter.
- The Docker images and `docker-compose.yml` have never been built.
- The Turkish strings were written by Claude and need a native speaker's review.
- The privacy notice has gaps that cannot be filled from the code: operator legal name, address,
  contact e-mail, hosting country and effective date. It also needs a legal review (KVKK, GDPR).
- `LICENSE` names "Mol2Drug" as the copyright holder; replace it with the publishing entity.
- No store accounts, store listing or screenshots yet.
