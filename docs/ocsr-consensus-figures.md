## Real images — `paper_images`

Measured 2026-12-03 against `http://127.0.0.1:9000/ocsr`.
n = 6 images. Engines (2, run one after the other):
molnextr, molscribe.
Median time per image: 6.63 s.

### Did agreement predict a correct reading?

| Agreement | n | Shown reading exactly right | Right skeleton, wrong stereo |
|---|---|---|---|
| agreed | 2 | 2/2 | 0 |
| disagreed | 2 | 1/2 | 0 |
| single | 1 | 1/1 | 0 |

### Each engine on its own

| Engine | Exactly right |
|---|---|
| molnextr | 2/5 |
| molscribe | 4/5 |
| at least one engine | 4/5 |
| every engine | 2/5 |

### What the model's own score would have said

| Shown reading | n | Model score range |
|---|---|---|
| exactly right | 4 | 0.301-0.740 |
| not exactly right | 1 | 0.579 |

### Tier distribution

| Agreement | n |
|---|---|
| agreed | 2 |
| disagreed | 2 |
| single | 1 |
| none | 1 |

### Every reading

**Screenshot 2026-12-01 at 11.19.05.png** — single
- ground truth: `CSCC[C@H](N)C(=O)N[C@@H](Cc1c[nH]c2ccccc12)C(=O)N[C@@H](CCCNC(=N)N)C(=O)N1CCC[C@H]1C(=O)N[C@@H](Cc1c[nH]c2ccccc12)C(=O)O`
- molscribe: `CSCC[C@H](N)C(=O)N[C@@H](Cc1c[nH]c2ccccc12)C(=O)N[C@@H](CCCNC(=N)N)C(=O)N1CCC[C@H]1C(=O)N[C@@H](Cc1c[nH]c2ccccc12)C(=O)O` — correct, score 0.386
- molnextr: `CSCCC(N)C(=O)NC(CC1=CNC2=C1C=CC=C2)C(=O)NC(CCCNC(=N)N)C(=O)N1CCCC1C(=O)NC(C[CH]1=CNC2=C1C=CC=C2)C(=O)O` — unverified [excluded: unparsable]

**Screenshot 2026-12-01 at 11.19.23.png** — agreed
- ground truth: `CSCC[C@H](N)C(=O)N[C@H]1Cc2cn(c3ccccc23)CCCC[C@@]2(C(=O)N[C@@H](Cc3c[nH]c4ccccc34)C(=O)O)CCCN2C(=O)[C@H](CCCNC(=N)N)NC1=O`
- molscribe: `CSCC[C@H](N)C(=O)N[C@H]1Cc2cn(c3ccccc23)CCCC[C@@]2(C(=O)N[C@@H](Cc3c[nH]c4ccccc34)C(=O)O)CCCN2C(=O)[C@H](CCCNC(=N)N)NC1=O` — correct, score 0.301
- molnextr: `CSCC[C@H](N)C(=O)N[C@H]1Cc2cn(c3ccccc23)CCCC[C@@]2(C(=O)N[C@@H](Cc3c[nH]c4ccccc34)C(=O)O)CCCN2C(=O)[C@H](CCCNC(=N)N)NC1=O` — correct

**Screenshot 2026-12-01 at 11.20.03.png** — none
- molscribe: `*[C@H](C)NC(=O)[C@H](CCc1ccccc1)NC(=O)c1cc(Cl)c(Cl)[nH]1` — unverified, score 0.897 [excluded: dummy_atoms]
- molnextr: `*[C@H](C)NC(=O)[C@H](CCc1ccccc1)NC(=O)c1cc(Cl)c(Cl)[nH]1` — unverified [excluded: dummy_atoms]

**Screenshot 2026-12-01 at 11.20.40.png** — disagreed
- ground truth: `CNC(=O)c1ccc(-c2ccccc2NS(C)(=O)=O)cc1O[C@@H]1CCN(C(=O)c2ccc(Br)s2)C1`
- molscribe: `CNC(=O)c1ccc(-c2ccccc2N[S@SP1](C)(=O)=O)cc1O[C@@H]1CCN(C(=O)c2ccc(Br)s2)C1` — correct, score 0.674
- molnextr: `CNC(=O)c1ccc(-c2ccc(NS(C)(=O)=O)cc2O[C@@H]2CCN(C(=O)c3ccc(Br)s3)C2)cc1O` — wrong

**Screenshot 2026-12-01 at 11.20.47.png** — agreed
- ground truth: `CNC(=O)c1ccc2c(c1)nc(-c1ccccn1)n2C1CCCC(NC(=O)c2ccc(Br)s2)C1`
- molscribe: `CNC(=O)c1ccc2c(c1)nc(-c1ccccn1)n2C1CCCC(NC(=O)c2ccc(Br)s2)C1` — correct, score 0.740
- molnextr: `CNC(=O)c1ccc2c(c1)nc(-c1ccccn1)n2C1CCCC(NC(=O)c2ccc(Br)s2)C1` — correct

**Screenshot 2026-12-01 at 11.21.02.png** — disagreed
- ground truth: `Cn1c(-c2c[nH]c3cc(C#N)ccc23)nc2ccc(C(=O)N3CCOC(c4ccccc4)C3CO)cc21`
- molscribe: `CCC.Cn1c(-c2c[nH]c3cc(C#N)ccc23)nc2ccc(C(=O)N3CCOC(c4ccccc4)C3CO)cc21` — wrong, score 0.579
- molnextr: `Cn1c(-c2c[nH]c3cc(O)ccc23)nc2ccc(C(=O)N3CCOC(c4ccccc4)C3CO)cc21` — wrong

