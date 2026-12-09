"""Agreement between independent OCSR engines.

Why this module exists, in one measurement: on the owner's own journal figures MolScribe's
confidence score ran *backwards*. The two readings that were correct scored 0.301 and 0.386; the
one that invented a propane chain scored 0.579. On clean RDKit renders the same score separated
correct (0.860-0.914) from incorrect (0.739, 0.036) perfectly well — but clean renders are not
what this app reads. Any threshold fitted to the clean set would have passed the fabrication and
rejected both correct readings.

So the score is not used as a verdict. Instead two engines that were trained separately read the
same image and their *answers* are compared. That is a signal we can state plainly ("two engines
read the same structure") and, unlike a model's self-assessment, one we can measure against known
answers. It is the approach behind published OCSR confidence work, where inter-engine agreement
separated correct from incorrect readings far better than any single model's own score.

What agreement is NOT: proof. Two engines trained on overlapping synthetic data can make the same
mistake, and correlated errors are expected. `agreed` means "two independent readings matched",
never "this is the right molecule", and the UI says exactly that.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Any, Optional

from rdkit import Chem
from rdkit import RDLogger
from rdkit.Chem import inchi as rd_inchi

# RDKit writes parse failures to stderr. A failed parse is an expected outcome here (it is one of
# the things being measured), so it is reported in `reason` rather than spilled into the log.
RDLogger.DisableLog("rdApp.error")

# A reading below this many heavy atoms is, in practice, a failed parse rather than a small
# molecule: OCSR models emit stray fragments when they cannot read a drawing. The floor is kept
# low on purpose — acetone (4) and acetic acid (4) are real things a paper can show, and this gate
# only decides whether a reading may VOTE, not whether the app will accept it. The stricter
# plausibility gate on the API side is a separate check with a separate job.
MIN_HEAVY_ATOMS = 4

# Degenerate repetition: the failure seen with a photograph of a leaf, which came back as a cloud
# of identical one-atom fragments. A genuine salt carries one or two counterions, not four copies
# of the same piece. This is our own heuristic from an observed failure, not a published constant.
MAX_IDENTICAL_FRAGMENTS = 4


@dataclass(frozen=True)
class Reading:
    """One engine's answer, after the validity gate has looked at it."""

    engine: str
    smiles: str
    valid: bool
    reason: Optional[str] = None          # why it cannot vote, when it cannot
    inchikey: Optional[str] = None        # full key: connectivity AND stereochemistry
    skeleton: Optional[str] = None        # InChIKey first block: connectivity only
    vote_key: Optional[str] = None        # what is actually compared (see `_keys`)

    def to_json(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v is not None and k != "vote_key"}


@dataclass(frozen=True)
class Agreement:
    tier: str
    engines_ran: list[str] = field(default_factory=list)
    engines_valid: list[str] = field(default_factory=list)
    votes: list[dict[str, Any]] = field(default_factory=list)

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


# The tiers. Deliberately not a score: there is nothing to average and nothing calibrated to
# average it against.
AGREED = "agreed"                # every valid reading gave the same structure, stereochemistry included
SKELETON_ONLY = "skeleton_only"  # same connectivity, but stereochemistry or protonation differs
DISAGREED = "disagreed"          # the engines read different molecules
SINGLE = "single"                # only one engine produced a readable structure
NONE = "none"                    # none did


def _repeated_fragments(mol: Chem.Mol) -> bool:
    frags = Chem.GetMolFrags(mol, asMols=True, sanitizeFrags=False)
    if len(frags) < MAX_IDENTICAL_FRAGMENTS:
        return False
    counts = Counter(Chem.MolToSmiles(f) for f in frags)
    return counts.most_common(1)[0][1] >= MAX_IDENTICAL_FRAGMENTS


def _keys(mol: Chem.Mol, smiles: str) -> tuple[Optional[str], Optional[str], str]:
    """(full InChIKey, skeleton block, vote key).

    InChIKey is the right comparison: it is canonical, it survives a different atom ordering, and
    its first block is connectivity alone, so "same molecule, different stereochemistry" can be
    told apart from "different molecule" without a second comparison.

    InChI generation fails for a minority of structures (some organometallics, some valence
    states). Rather than discard such a reading, the canonical SMILES stands in as the vote key —
    it is equally deterministic across engines, it just carries no skeleton/stereo split, so those
    readings can reach `agreed` or `disagreed` but never `skeleton_only`.
    """
    key = rd_inchi.MolToInchiKey(mol) or ""
    if key and "-" in key:
        return key, key.split("-", 1)[0], key
    return None, None, "smi:" + Chem.MolToSmiles(mol, canonical=True)


def gate(engine: str, smiles: str) -> Reading:
    """Decide whether one engine's reading is solid enough to vote.

    Nothing here judges whether the reading is *right* — that is the whole point of the vote.
    These are the checks that remove answers which cannot be compared meaningfully: an unparsable
    string, a Markush structure with R-groups, a scrap too small to be a molecule, and the
    repetition pattern a model produces when handed something that is not a structure at all.
    """
    smiles = (smiles or "").strip()
    if not smiles:
        return Reading(engine, "", False, "empty")

    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return Reading(engine, smiles, False, "unparsable")
    if any(a.GetAtomicNum() == 0 for a in mol.GetAtoms()):
        # R-groups and attachment points: a legitimate thing for a paper to draw, and a legitimate
        # reading, but two engines placing "*" differently is not a chemical disagreement and
        # properties cannot be computed from it either way.
        return Reading(engine, smiles, False, "dummy_atoms")
    if mol.GetNumHeavyAtoms() < MIN_HEAVY_ATOMS:
        return Reading(engine, smiles, False, "too_small")
    if _repeated_fragments(mol):
        return Reading(engine, smiles, False, "repeated_fragments")

    full, skeleton, vote = _keys(mol, smiles)
    return Reading(engine, smiles, True, None, full, skeleton, vote)


def agree(readings: list[Reading]) -> Agreement:
    """Compare the readings that passed the gate.

    Written for any number of engines, not two: DECIMER is the planned third and a three-way split
    needs the vote counts, not a boolean. With two engines the tiers below are just the two-engine
    case of the same rule.
    """
    ran = [r.engine for r in readings]
    valid = [r for r in readings if r.valid]
    names = [r.engine for r in valid]

    groups: dict[str, list[Reading]] = {}
    for r in valid:
        groups.setdefault(r.vote_key or "", []).append(r)
    votes = [
        {
            "engines": [r.engine for r in group],
            "smiles": group[0].smiles,
            **({"inchikey": group[0].inchikey} if group[0].inchikey else {}),
            **({"skeleton": group[0].skeleton} if group[0].skeleton else {}),
        }
        # Most-supported first; ties broken by engine order so the output is deterministic.
        for group in sorted(groups.values(), key=lambda g: (-len(g), ran.index(g[0].engine)))
    ]

    if not valid:
        tier = NONE
    elif len(valid) == 1:
        tier = SINGLE
    elif len(groups) == 1:
        tier = AGREED
    else:
        skeletons = {r.skeleton for r in valid}
        # `None` means InChI failed for that reading, so a shared skeleton cannot be claimed.
        tier = SKELETON_ONLY if len(skeletons) == 1 and None not in skeletons else DISAGREED

    return Agreement(tier=tier, engines_ran=ran, engines_valid=names, votes=votes)


def primary(readings: list[Reading]) -> Optional[Reading]:
    """Which reading the app shows as *the* structure.

    Engine order decides, not the vote: the first engine listed stays primary even when it is
    outvoted, because quietly swapping in another engine's answer would hide the disagreement the
    user is being asked to look at. The one exception is a reading that failed the gate — showing
    an unparsable string as the structure helps nobody — so the first *valid* reading wins, and
    only when none is valid does the first engine's raw reading stand, so the user still sees what
    was read and the app's own invalid-structure path takes over.
    """
    for r in readings:
        if r.valid:
            return r
    return readings[0] if readings else None
