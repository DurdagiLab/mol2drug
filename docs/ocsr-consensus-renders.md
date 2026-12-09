## Clean RDKit renders (not literature)

Measured 2026-12-03 against `http://127.0.0.1:9000/ocsr`.
n = 16 images. Engines (2, run one after the other):
molnextr, molscribe.
Median time per image: 6.03 s.

### Did agreement predict a correct reading?

| Agreement | n | Shown reading exactly right | Right skeleton, wrong stereo |
|---|---|---|---|
| agreed | 12 | 12/12 | 0 |
| disagreed | 2 | 2/2 | 0 |
| single | 2 | 0/2 | 1 |

### Each engine on its own

| Engine | Exactly right |
|---|---|
| molnextr | 12/16 |
| molscribe | 14/16 |
| at least one engine | 14/16 |
| every engine | 12/16 |

### What the model's own score would have said

| Shown reading | n | Model score range |
|---|---|---|
| exactly right | 14 | 0.860-0.914 |
| not exactly right | 2 | 0.036-0.739 |

### Tier distribution

| Agreement | n |
|---|---|
| agreed | 12 |
| disagreed | 2 |
| single | 2 |

### Every reading

**aspirin** — agreed
- ground truth: `CC(=O)Oc1ccccc1C(=O)O`
- molscribe: `CC(=O)Oc1ccccc1C(=O)O` — correct, score 0.905
- molnextr: `CC(=O)Oc1ccccc1C(=O)O` — correct

**paracetamol** — agreed
- ground truth: `CC(=O)Nc1ccc(O)cc1`
- molscribe: `CC(=O)Nc1ccc(O)cc1` — correct, score 0.914
- molnextr: `CC(=O)Nc1ccc(O)cc1` — correct

**ibuprofen** — agreed
- ground truth: `CC(C)Cc1ccc(cc1)C(C)C(=O)O`
- molscribe: `CC(C)Cc1ccc(C(C)C(=O)O)cc1` — correct, score 0.884
- molnextr: `CC(C)Cc1ccc(C(C)C(=O)O)cc1` — correct

**naproxen** — disagreed
- ground truth: `COc1ccc2cc(ccc2c1)[C@H](C)C(=O)O`
- molscribe: `COc1ccc2cc([C@H](C)C(=O)O)ccc2c1` — correct, score 0.860
- molnextr: `Cc1ccc2cc([C@H](C)C(=O)O)ccc2c1` — wrong

**caffeine** — agreed
- ground truth: `Cn1cnc2c1c(=O)n(C)c(=O)n2C`
- molscribe: `Cn1c(=O)c2c(ncn2C)n(C)c1=O` — correct, score 0.897
- molnextr: `Cn1c(=O)c2c(ncn2C)n(C)c1=O` — correct

**diclofenac** — agreed
- ground truth: `OC(=O)Cc1ccccc1Nc1c(Cl)cccc1Cl`
- molscribe: `O=C(O)Cc1ccccc1Nc1c(Cl)cccc1Cl` — correct, score 0.909
- molnextr: `O=C(O)Cc1ccccc1Nc1c(Cl)cccc1Cl` — correct

**sulfamethoxazole** — agreed
- ground truth: `Cc1cc(NS(=O)(=O)c2ccc(N)cc2)no1`
- molscribe: `Cc1cc(N[S@SP3](=O)(=O)c2ccc(N)cc2)no1` — correct, score 0.892
- molnextr: `Cc1cc(NS(=O)(=O)c2ccc(N)cc2)no1` — correct

**omeprazole** — agreed
- ground truth: `COc1ccc2[nH]c(S(=O)Cc3ncc(C)c(OC)c3C)nc2c1`
- molscribe: `COc1ccc2[nH]c(S(=O)Cc3ncc(C)c(OC)c3C)nc2c1` — correct, score 0.881
- molnextr: `COc1ccc2[nH]c(S(=O)Cc3ncc(C)c(OC)c3C)nc2c1` — correct

**atorvastatin** — agreed
- ground truth: `CC(C)c1c(C(=O)Nc2ccccc2)c(-c2ccccc2)c(-c2ccc(F)cc2)n1CC[C@@H](O)C[C@@H](O)CC(=O)O`
- molscribe: `CC(C)c1c(C(=O)Nc2ccccc2)c(-c2ccccc2)c(-c2ccc(F)cc2)n1CC[C@@H](O)C[C@@H](O)CC(=O)O` — correct, score 0.897
- molnextr: `CC(C)c1c(C(=O)Nc2ccccc2)c(-c2ccccc2)c(-c2ccc(F)cc2)n1CC[C@@H](O)C[C@@H](O)CC(=O)O` — correct

**metformin** — agreed
- ground truth: `CN(C)C(=N)N=C(N)N`
- molscribe: `CN(C)C(=N)N=C(N)N` — correct, score 0.903
- molnextr: `CN(C)C(=N)N=C(N)N` — correct

**amoxicillin** — single
- ground truth: `CC1(C)S[C@@H]2[C@H](NC(=O)[C@H](N)c3ccc(O)cc3)C(=O)N2[C@H]1C(=O)O`
- molscribe: `[H][C@@]12SC(C)(C)[C@H](C(=O)O)N1C(=O)[C@H]2NC(=O)[C@H](N)c1ccc(O)cc1` — stereochemistry wrong, score 0.739
- molnextr: `*[C@@]12SC(C)(C)[C@H](C(=O)O)N1C(=O)[C@H]2NC(=O)[C@H](N)c1ccc(O)cc1` — unverified [excluded: dummy_atoms]

**warfarin** — agreed
- ground truth: `CC(=O)CC(c1ccccc1)c1c(O)c2ccccc2oc1=O`
- molscribe: `CC(=O)CC(c1ccccc1)c1c(O)c2ccccc2oc1=O` — correct, score 0.894
- molnextr: `CC(=O)CC(c1ccccc1)c1c(O)c2ccccc2oc1=O` — correct

**fluoxetine** — disagreed
- ground truth: `CNCCC(Oc1ccc(cc1)C(F)(F)F)c1ccccc1`
- molscribe: `CNCCC(Oc1ccc(C(F)(F)F)cc1)c1ccccc1` — correct, score 0.860
- molnextr: `[3H]C([3H])([3H])c1ccc(OC(CCNC)c2ccccc2)cc1` — wrong

**morphine** — single
- ground truth: `CN1CC[C@]23c4c5ccc(O)c4O[C@H]2[C@@H](O)C=C[C@H]3[C@H]1C5`
- molscribe: `[H][C]1N(C)C[C][C@]23c4c5ccc(O)c4OC2([H])[C@@H](O)C=C[C@]13C5` — wrong, score 0.036
- molnextr: `*C12C3C[CH]45C67=C38C=CC(O)=C6OC43(*)C(O)C=CC15(C8)C=73CCN2C` — unverified [excluded: unparsable]

**levodopa** — agreed
- ground truth: `N[C@@H](Cc1ccc(O)c(O)c1)C(=O)O`
- molscribe: `N[C@@H](Cc1ccc(O)c(O)c1)C(=O)O` — correct, score 0.911
- molnextr: `N[C@@H](Cc1ccc(O)c(O)c1)C(=O)O` — correct

**ciprofloxacin** — agreed
- ground truth: `OC(=O)c1cn(C2CC2)c2cc(N3CCNCC3)c(F)cc2c1=O`
- molscribe: `O=C(O)c1cn(C2CC2)c2cc(N3CCNCC3)c(F)cc2c1=O` — correct, score 0.910
- molnextr: `O=C(O)c1cn(C2CC2)c2cc(N3CCNCC3)c(F)cc2c1=O` — correct

