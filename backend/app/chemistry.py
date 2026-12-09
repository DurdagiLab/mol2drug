"""RDKit validation, standardisation-lite, depiction and descriptor layer.

Design rules
1. A structure is "valid" only if it fully sanitises. Valence errors are errors, never warnings.
2. Descriptors are computed only for complete structures (no dummy atoms / R-groups).
3. Every descriptor refers to `parent_smiles` (largest organic fragment); identifiers refer to the
   structure as drawn. Both are exposed so the two are never silently mixed.
4. Atom indices from OCSR confidences are trusted only if they index the same atom ordering
   we parse, i.e. when a molfile was supplied.
"""
from typing import Optional

from rdkit import Chem, rdBase
from rdkit.Chem import Crippen, Descriptors, QED, rdMolDescriptors as D
from rdkit.Chem.Draw import rdMolDraw2D

from app import rules as rule_sets

import os
import sys

from app.alerts import find_alerts
from app.config import Settings, get_settings
from app.schemas import (
    Issue,
    MoleculeAnalysisResponse,
    PhysicochemicalProperties,
    RuleResult,
    SourceMode,
    StructuralAlert,
    UncertainFeature,
)

_ERR = (1.0, 0.25, 0.35)  # highlight: hard error
_WARN = (1.0, 0.7, 0.1)  # highlight: low confidence / undefined stereo

# Elements the property models are actually fitted for: Wildman-Crippen logP (1999) and Ertl TPSA
# (2000) are parameterised for H, C, N, O, F, P, S and the heavier halogens, and QED/Lipinski/Veber
# were derived on organic drugs. RDKit does not refuse anything else -- it silently applies a single
# catch-all contribution (-0.3808 for Si/Se/As/alkali..., -0.0025 and zero MR for metals), so
# Cl[Pt]Cl is handed back as "logP 1.38, QED 0.62". That is a placeholder presented as a measurement,
# so descriptors that depend on these models are withheld instead (same rule as dummy atoms).
# Counting descriptors (formula, masses, atom/ring/bond counts, H-bond donor/acceptor counts) are
# exact for any element and are still reported.
_DESCRIPTOR_ELEMENTS = frozenset({1, 6, 7, 8, 9, 15, 16, 17, 35, 53})

# Ertl & Schuffenhauer's synthetic accessibility score ships with RDKit but lives in Contrib,
# which is not on the import path. Loaded once, and absent rather than faked if it is missing.
try:
    from rdkit import RDConfig

    sys.path.append(os.path.join(RDConfig.RDContribDir, "SA_Score"))
    import sascorer  # noqa: E402
except Exception:  # pragma: no cover - depends on the RDKit build
    sascorer = None

# --- plausibility of an OCSR reading -----------------------------------------------------------
# A recognition model always returns *something*. Given a photograph with no chemistry in it, the
# model used here answers with a cloud of disconnected lone atoms, which sanitises cleanly and was
# being presented as a valid structure with descriptors computed for one stray atom.
#
# These bounds describe what a drawing of one molecule looks like, not what chemistry allows:
# a structure plus its counter-ions and solvate, where the structure itself is drawn once. They are
# applied ONLY to model readings. A person typing a SMILES means what they typed, so manual entry
# is never gated by them -- which is also the way out if a reading is rejected unfairly.
_MAX_PLAUSIBLE_FRAGMENTS = 6
_MIN_PARENT_HEAVY_ATOMS = 3  # low enough to keep real inorganics such as cisplatin (PtCl2)


def _draw_svg(
    mol: Chem.Mol, highlight: dict[int, tuple[float, float, float]], light: bool = False
) -> Optional[str]:
    """Transparent-background SVG; dark-UI palette by default, light-UI palette if light=True.
    Returns None on any depiction failure."""
    try:
        m = Chem.Mol(mol)
        m.UpdatePropertyCache(strict=False)
        d = rdMolDraw2D.MolDraw2DSVG(480, 320)
        opts = d.drawOptions()
        if not light:
            rdMolDraw2D.SetDarkMode(opts)
        opts.clearBackground = False
        opts.addStereoAnnotation = True
        opts.padding = 0.08
        idx = [i for i in highlight if i < m.GetNumAtoms()]
        d.DrawMolecule(
            m,
            highlightAtoms=idx,
            highlightAtomColors={i: highlight[i] for i in idx},
            highlightBonds=[],
        )
        d.FinishDrawing()
        svg = d.GetDrawingText()
        return svg.split("?>", 1)[-1].strip() if svg.lstrip().startswith("<?xml") else svg
    except Exception:  # depiction must never break validation
        return None


def depict(smiles: str) -> tuple[Optional[str], Optional[str]]:
    """Plain (dark, light) depictions of a SMILES, with no highlighting.

    Used to draw the *other* engines' readings when the engines disagree, so the user compares two
    structures instead of a structure and a string. Deliberately un-highlighted: the uncertainty
    marks on the primary depiction come from one model's per-atom scores and would mean nothing
    transplanted onto a different model's reading.
    """
    mol = Chem.MolFromSmiles(smiles or "", sanitize=False)
    if mol is None:
        return None, None
    try:
        mol.UpdatePropertyCache(strict=False)
        Chem.SetAromaticity(mol, Chem.AromaticityModel.AROMATICITY_RDKIT)
    except Exception:
        return None, None
    return _draw_svg(mol, {}), _draw_svg(mol, {}, light=True)


def _fail(
    raw: str, mode: SourceMode, conf: Optional[float], feats: list[UncertainFeature],
    issues: list[Issue], is_mock: bool, svg: Optional[str] = None, svg_light: Optional[str] = None,
) -> MoleculeAnalysisResponse:
    return MoleculeAnalysisResponse(
        is_chemically_valid=False, is_mock=is_mock, source_mode=mode, raw_smiles=raw,
        overall_confidence=conf, uncertain_features=feats, issues=issues, svg=svg, svg_light=svg_light,
    )


def _unsupported_elements(p: Chem.Mol) -> list[int]:
    """Indices of atoms outside the fitted domain of the logP/TPSA/QED models."""
    return [a.GetIdx() for a in p.GetAtoms() if a.GetAtomicNum() not in _DESCRIPTOR_ELEMENTS]


def _choose_parent(frag_mols: list[Chem.Mol]) -> tuple[Chem.Mol, bool]:
    """Largest organic fragment, deterministically; returns (parent, ambiguous).

    RDKit's LargestFragmentChooser(preferOrganic=True) returns the *first* fragment when none
    contains carbon, so cisplatin (N.N.Cl[Pt]Cl) came back as ammonia and was described with
    ammonia's mass. Here: prefer carbon-containing fragments, then most heavy atoms, then mass,
    then canonical SMILES so the answer never depends on input order. `ambiguous` is True when the
    winner ties with a *different* structure (a 1:1 co-crystal has no single "largest" fragment).
    """
    if len(frag_mols) == 1:
        return frag_mols[0], False
    organic = [f for f in frag_mols if any(a.GetAtomicNum() == 6 for a in f.GetAtoms())]
    pool = organic or frag_mols
    best = max(pool, key=lambda f: (f.GetNumHeavyAtoms(), round(Descriptors.MolWt(f), 4),
                                    Chem.MolToSmiles(f)))
    # "Largest" means heavy-atom count; mass and SMILES only break the tie reproducibly. If two
    # different structures tie on that count, the choice is arbitrary chemistry and must be said.
    top = best.GetNumHeavyAtoms()
    contenders = {Chem.MolToSmiles(f) for f in pool if f.GetNumHeavyAtoms() == top}
    return best, len(contenders) > 1


def _stereocentres(p: Chem.Mol) -> tuple[int, int]:
    """(defined, undefined) tetrahedral centres — a direct measure of how much is left ambiguous."""
    defined = undefined = 0
    for si in Chem.FindPotentialStereo(p):
        if si.type != Chem.StereoType.Atom_Tetrahedral:
            continue
        if si.specified == Chem.StereoSpecified.Unspecified:
            undefined += 1
        else:
            defined += 1
    return defined, undefined


def _properties(p: Chem.Mol, modelled: bool) -> tuple[PhysicochemicalProperties, list]:
    """`modelled` False -> every value that comes from a fitted model is left out, not guessed."""
    mol_wt = Descriptors.MolWt(p)
    hbd = int(D.CalcNumLipinskiHBD(p))
    hba = int(D.CalcNumLipinskiHBA(p))
    rotb = int(D.CalcNumRotatableBonds(p))
    heavy = p.GetNumHeavyAtoms()
    aromatic = int(D.CalcNumAromaticRings(p))
    defined_sc, undefined_sc = _stereocentres(p)
    base = dict(
        formula=D.CalcMolFormula(p),
        molecular_weight=round(mol_wt, 2),
        exact_mass=round(D.CalcExactMolWt(p), 4),
        hbd=hbd, hba=hba,
        rotatable_bonds=rotb,
        heavy_atom_count=heavy,
        ring_count=int(D.CalcNumRings(p)),
        aromatic_ring_count=aromatic,
        heterocycle_count=int(D.CalcNumHeterocycles(p)),
        formal_charge=Chem.GetFormalCharge(p),
        fraction_csp3=round(float(D.CalcFractionCSP3(p)), 3),
        defined_stereocentres=defined_sc,
        undefined_stereocentres=undefined_sc,
    )
    if not modelled:
        # Without logP and TPSA almost every rule abstains, which is the honest outcome.
        return PhysicochemicalProperties(**base), rule_sets.evaluate(
            mw=mol_wt, logp=None, tpsa=None, hbd=hbd, hba=hba, rotatable=rotb,
            heavy_atoms=heavy, molar_refractivity=None, aromatic_rings=aromatic)

    logp = Crippen.MolLogP(p)
    mr = Crippen.MolMR(p)
    tpsa = D.CalcTPSA(p)  # includeSandP=False (Ertl 2000 default)
    sa = None
    if sascorer is not None:
        try:
            sa = round(float(sascorer.calculateScore(p)), 2)
        except Exception:
            sa = None
    props = PhysicochemicalProperties(
        **base,
        crippen_logp=round(logp, 2),
        crippen_mr=round(mr, 2),
        tpsa=round(tpsa, 2),
        qed=round(QED.qed(p), 3),
        sa_score=sa,
    )
    return props, rule_sets.evaluate(
        mw=mol_wt, logp=logp, tpsa=tpsa, hbd=hbd, hba=hba, rotatable=rotb,
        heavy_atoms=heavy, molar_refractivity=mr, aromatic_rings=aromatic)


def analyze_smiles(
    raw_smiles: str,
    source_mode: SourceMode,
    confidence: Optional[float] = None,
    uncertain_features: Optional[list[UncertainFeature]] = None,
    molfile: Optional[str] = None,
    is_mock: bool = False,
    settings: Optional[Settings] = None,
) -> MoleculeAnalysisResponse:
    cfg = settings or get_settings()
    feats = list(uncertain_features or [])
    raw = (raw_smiles or "").strip()
    issues: list[Issue] = []

    if not raw and not molfile:
        return _fail(raw, source_mode, confidence, feats,
                     [Issue(code="EMPTY_INPUT", severity="error", message="Empty structure.")], is_mock)
    if len(raw) > cfg.max_smiles_len:
        return _fail(raw[:80] + "…", source_mode, confidence, feats,
                     [Issue(code="TOO_LONG", severity="error", message="SMILES exceeds length limit.")], is_mock)

    # --- parse (never sanitise implicitly: we want structured, atom-level diagnostics) ---
    with rdBase.BlockLogs():
        if molfile:
            mol = Chem.MolFromMolBlock(molfile, sanitize=False, removeHs=False)
        else:
            mol = Chem.MolFromSmiles(raw, sanitize=False)
        if mol is None:
            return _fail(raw, source_mode, confidence, feats,
                         [Issue(code="PARSE_ERROR", severity="error",
                                message="Could not parse the structure (check brackets, ring closures, atom symbols).")],
                         is_mock)
        if mol.GetNumHeavyAtoms() > cfg.max_heavy_atoms:
            return _fail(raw, source_mode, confidence, feats,
                         [Issue(code="TOO_LARGE", severity="error", message="Structure exceeds heavy-atom limit.")], is_mock)

        # Atom indices are meaningful only when they index the mol we just parsed.
        if not molfile:
            for f in feats:
                f.atom_indices, f.bond_indices = [], []

        problems = Chem.DetectChemistryProblems(mol)
        if problems:
            hl: dict[int, tuple[float, float, float]] = {}
            for p in problems:
                idxs = list(p.GetAtomIndices()) if hasattr(p, "GetAtomIndices") else [p.GetAtomIdx()]
                for i in idxs:
                    hl[i] = _ERR
                issues.append(Issue(code=p.GetType(), severity="error", message=p.Message(), atom_indices=idxs))
            return _fail(raw, source_mode, confidence, feats, issues, is_mock,
                         svg=_draw_svg(mol, hl), svg_light=_draw_svg(mol, hl, light=True))

        Chem.SanitizeMol(mol)  # cannot raise now: DetectChemistryProblems was empty
        # Perceive stereo from what was actually drawn/written before asking what is undefined.
        # Without this, parsing with sanitize=False leaves double-bond stereo unperceived and every
        # fully defined E/Z bond (SMILES directional bonds, molfile coordinates) is falsely reported
        # as UNDEFINED_STEREO. cleanIt=True also drops stereo flags on non-stereogenic atoms.
        Chem.AssignStereochemistry(mol, cleanIt=True, force=True)

        # --- completeness: R-groups / attachment points / abbreviations -> no descriptors ---
        dummies = [a.GetIdx() for a in mol.GetAtoms() if a.GetAtomicNum() == 0]
        if dummies:
            issues.append(Issue(
                code="DUMMY_ATOMS", severity="warning", atom_indices=dummies,
                message="Structure contains undefined atoms (*, R-group, abbreviation). "
                        "Descriptors are withheld; resolve the substituents first."))

        # --- stereo completeness (centres and double bonds) ---
        unspec_atoms, unspec_bonds = [], []
        for si in Chem.FindPotentialStereo(mol):
            if si.specified == Chem.StereoSpecified.Unspecified:
                if si.type == Chem.StereoType.Atom_Tetrahedral:
                    unspec_atoms.append(si.centeredOn)
                elif si.type == Chem.StereoType.Bond_Double:
                    unspec_bonds.append(si.centeredOn)
        if unspec_atoms or unspec_bonds:
            issues.append(Issue(
                code="UNDEFINED_STEREO", severity="warning", atom_indices=unspec_atoms,
                message=f"{len(unspec_atoms)} stereocentre(s) and {len(unspec_bonds)} double bond(s) "
                        "have undefined configuration; the result is a stereoisomer mixture/ambiguous."))

        # --- radicals: usually a misread hydrogen on an OCSR result, and outside every model's domain ---
        radicals = [a.GetIdx() for a in mol.GetAtoms() if a.GetNumRadicalElectrons()]
        if radicals:
            issues.append(Issue(
                code="RADICAL_ELECTRONS", severity="warning", atom_indices=radicals,
                message=f"{len(radicals)} atom(s) carry unpaired electrons; check for a missing "
                        "hydrogen or bond in the drawing."))

        # --- fragments: descriptors refer to the parent ---
        frags = Chem.GetMolFrags(mol)
        parent, ambiguous_parent = _choose_parent(list(Chem.GetMolFrags(mol, asMols=True)))
        if len(frags) > 1:
            issues.append(Issue(
                code="MULTI_FRAGMENT", severity="info",
                message=f"{len(frags)} fragments (salt/co-former?). Descriptors refer to the largest organic fragment."))
        # A minor fragment made only of carbon and hydrogen is not a co-former. Counter-ions,
        # water and the usual salt formers all carry a heteroatom, so a bare alkane beside a drug
        # is a recognition artifact — found on a real journal figure, where the model added a
        # propane next to a correctly read benzimidazole. Warned about, never removed: deleting
        # part of a reading would be a worse kind of silence.
        if source_mode in ("paper", "hand_drawn") and len(frags) > 1:
            parent_smi_ = Chem.MolToSmiles(parent)
            strays = [
                Chem.MolToSmiles(f) for f in Chem.GetMolFrags(mol, asMols=True)
                if Chem.MolToSmiles(f) != parent_smi_
                and all(a.GetAtomicNum() in (1, 6) for a in f.GetAtoms())
            ]
            if strays:
                issues.append(Issue(
                    code="SUSPECT_FRAGMENT", severity="warning",
                    message=f"A separate hydrocarbon fragment was read ({', '.join(strays[:3])}). "
                            "Salts and solvates carry a heteroatom, so this is more likely "
                            "something in the image that is not part of the structure."))

        if ambiguous_parent:
            issues.append(Issue(
                code="AMBIGUOUS_PARENT", severity="warning",
                message="Two or more different fragments are equally large, so no single parent "
                        "structure can be chosen; descriptors refer to only one of them."))

        canonical = Chem.MolToSmiles(mol)
        inchi = Chem.MolToInchi(mol) or None
        inchikey = Chem.MolToInchiKey(mol) if inchi else None
        mol_block = Chem.MolToMolBlock(mol)

        # --- does this reading look like a drawing of one molecule at all? ---
        if source_mode in ("paper", "hand_drawn"):
            frag_smiles = [Chem.MolToSmiles(f) for f in Chem.GetMolFrags(mol, asMols=True)]
            parent_smi = Chem.MolToSmiles(parent)
            reason = None
            if len(frags) > _MAX_PLAUSIBLE_FRAGMENTS:
                reason = f"{len(frags)} separate fragments"
            elif parent.GetNumHeavyAtoms() < _MIN_PARENT_HEAVY_ATOMS:
                reason = f"the largest fragment has only {parent.GetNumHeavyAtoms()} heavy atom(s)"
            elif frag_smiles.count(parent_smi) > 1:
                # The main structure appearing twice means several structures in the image, which
                # this pipeline does not handle -- not one molecule to analyse.
                reason = "the same structure appears more than once"
            if reason:
                hl = {i: _ERR for i in range(min(mol.GetNumAtoms(), 200))}
                return _fail(
                    raw, source_mode, confidence, feats,
                    [Issue(code="IMPLAUSIBLE_READING", severity="error",
                           message=f"This does not look like a drawing of a single molecule "
                                   f"({reason}). The image may not contain a structure, or it may "
                                   f"not have been read. Enter the SMILES directly if you have it.")],
                    is_mock, svg=_draw_svg(mol, hl), svg_light=_draw_svg(mol, hl, light=True))

        # --- structural alerts: published substructure filters, matched on the parent ---
        # Indices are kept only for a single-fragment structure, where the depicted mol and the
        # parent have the same atom order; otherwise they would highlight the wrong atoms.
        alerts: list[StructuralAlert] = []
        alerts_screened = False
        if not dummies:
            try:
                single = len(frags) == 1
                hits = find_alerts(mol if single else parent)
                alerts = [
                    StructuralAlert(
                        name=a.name, catalog=a.catalog, reference=a.reference,
                        atom_indices=a.atom_indices if single else [],
                    )
                    for a in hits
                ]
                alerts_screened = True
            except Exception as exc:  # a filter failure is reported, never silently "no alerts"
                issues.append(Issue(code="ALERT_SCREEN_FAILED", severity="warning",
                                    message=f"Structural-alert screening failed: {type(exc).__name__}"))

        props = None
        computed_rules: list = []
        if not dummies:
            exotic = _unsupported_elements(parent)
            if exotic:
                issues.append(Issue(
                    code="UNSUPPORTED_ELEMENTS", severity="warning", atom_indices=exotic,
                    message="The structure contains elements outside the fitted domain of the logP, "
                            "TPSA and QED models (metals, metalloids, main-group elements beyond the "
                            "halogens). Those values and the Lipinski/Veber verdicts are withheld; "
                            "composition and counts are still exact."))
            try:
                props, computed_rules = _properties(parent, modelled=not exotic)
            except Exception as exc:  # descriptor failure is reported, not hidden
                issues.append(Issue(code="DESCRIPTOR_FAILURE", severity="warning",
                                    message=f"Descriptor calculation failed: {type(exc).__name__}"))

        hl = {}
        for f in feats:
            if f.confidence < cfg.low_conf_threshold:
                for i in f.atom_indices:
                    hl[i] = _WARN
        for i in unspec_atoms:
            hl.setdefault(i, _WARN)
        svg = _draw_svg(mol, hl)
        svg_light = _draw_svg(mol, hl, light=True)

    if not any(i.severity in ("error", "warning") for i in issues):
        issues.append(Issue(code="OK", severity="info", message="Passed RDKit sanitisation."))

    return MoleculeAnalysisResponse(
        is_chemically_valid=True, is_mock=is_mock, source_mode=source_mode, raw_smiles=raw,
        canonical_smiles=canonical, parent_smiles=Chem.MolToSmiles(parent), fragment_count=len(frags),
        inchi=inchi, inchikey=inchikey, mol_block=mol_block, svg=svg, svg_light=svg_light,
        overall_confidence=None if confidence is None else round(confidence, 3),
        uncertain_features=feats, issues=issues, properties=props,
        alerts=alerts, alerts_screened=alerts_screened,
        rules=[RuleResult(**vars(r)) for r in computed_rules],
    )
