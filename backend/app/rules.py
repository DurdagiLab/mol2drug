"""Published drug-likeness and developability rules, evaluated and cited.

Each rule is a line someone drew across a property space and published with the data behind it.
They disagree with each other on purpose: Lipinski describes oral absorption in a 1997 compound
set, Congreve's Rule of 3 describes fragments, and Pfizer's 3/75 is about toxicity risk rather
than absorption at all. So the result is a list of named verdicts with their citations and the
exact criteria, never a single "drug-likeness score" — averaging them would invent a quantity none
of the authors defined.

A rule abstains (`passed = None`) when an input it needs is unavailable, which happens for
structures outside the fitted domain of logP and TPSA. Abstaining is not failing.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class RuleResult:
    id: str
    name: str
    passed: Optional[bool]  # None = could not be evaluated
    detail: str             # which criteria were met or missed, in the rule's own terms
    citation: str
    scope: str              # what the rule was derived to describe


def evaluate(
    *, mw: float, logp: Optional[float], tpsa: Optional[float], hbd: int, hba: int,
    rotatable: int, heavy_atoms: int, molar_refractivity: Optional[float],
    aromatic_rings: int,
) -> list[RuleResult]:
    out: list[RuleResult] = []

    def add(rid: str, name: str, checks: list[tuple[str, Optional[bool]]], citation: str,
            scope: str, allowed_violations: int = 0) -> None:
        if any(ok is None for _, ok in checks):
            out.append(RuleResult(rid, name, None,
                                  "Needs a property that is not defined for this structure.",
                                  citation, scope))
            return
        failed = [text for text, ok in checks if not ok]
        passed = len(failed) <= allowed_violations
        detail = ("All criteria met." if not failed
                  else f"{len(failed)} not met: " + "; ".join(failed))
        out.append(RuleResult(rid, name, passed, detail, citation, scope))

    none_safe = lambda v, f: None if v is None else f(v)  # noqa: E731

    add("lipinski", "Lipinski Rule of 5", [
        ("MW > 500", mw <= 500),
        ("logP > 5", none_safe(logp, lambda v: v <= 5)),
        ("HBD > 5", hbd <= 5),
        ("HBA > 10", hba <= 10),
    ], "Lipinski CA et al. Adv Drug Deliv Rev 1997, 23, 3-25.",
        "Oral absorption of drug-like compounds. At most one violation, by the authors' own convention.",
        allowed_violations=1)

    add("veber", "Veber", [
        ("rotatable bonds > 10", rotatable <= 10),
        ("TPSA > 140", none_safe(tpsa, lambda v: v <= 140)),
    ], "Veber DF et al. J Med Chem 2002, 45, 2615-2623.",
        "Oral bioavailability in rats, from a 1,100-compound set.")

    add("ghose", "Ghose", [
        ("MW outside 160-480", 160 <= mw <= 480),
        ("logP outside -0.4-5.6", none_safe(logp, lambda v: -0.4 <= v <= 5.6)),
        ("molar refractivity outside 40-130",
         none_safe(molar_refractivity, lambda v: 40 <= v <= 130)),
        ("heavy atoms outside 20-70", 20 <= heavy_atoms <= 70),
    ], "Ghose AK, Viswanadhan VN, Wendoloski JJ. J Comb Chem 1999, 1, 55-68.",
        "Qualifying range for drug-like molecules, from a comparative analysis of known drugs.")

    add("egan", "Egan", [
        ("TPSA > 131.6", none_safe(tpsa, lambda v: v <= 131.6)),
        ("logP outside -1-5.88", none_safe(logp, lambda v: -1 <= v <= 5.88)),
    ], "Egan WJ, Merz KM, Baldwin JJ. J Med Chem 2000, 43, 3867-3877.",
        "Passive intestinal absorption.")

    add("muegge", "Muegge", [
        ("MW outside 200-600", 200 <= mw <= 600),
        ("logP outside -2-5", none_safe(logp, lambda v: -2 <= v <= 5)),
        ("TPSA > 150", none_safe(tpsa, lambda v: v <= 150)),
        ("more than 7 rotatable bonds", rotatable <= 7),
        ("HBA > 10", hba <= 10),
        ("HBD > 5", hbd <= 5),
    ], "Muegge I, Heald SL, Brittelli D. J Med Chem 2001, 44, 1841-1846.",
        "Pharmacophore-point filter separating drugs from non-drugs.")

    add("ro3", "Rule of 3 (fragment)", [
        ("MW > 300", mw <= 300),
        ("logP > 3", none_safe(logp, lambda v: v <= 3)),
        ("HBD > 3", hbd <= 3),
        ("HBA > 3", hba <= 3),
        ("more than 3 rotatable bonds", rotatable <= 3),
    ], "Congreve M et al. Drug Discov Today 2003, 8, 876-877.",
        "Fragments for fragment-based screening, NOT finished drugs. A drug-sized molecule is "
        "expected to fail this.")

    # The two developability rules below are about risk, not absorption: failing them is a reason
    # to look, not a defect.
    add("pfizer_3_75", "Pfizer 3/75", [
        ("logP > 3 and TPSA < 75 together",
         None if (logp is None or tpsa is None) else not (logp > 3 and tpsa < 75)),
    ], "Hughes JD et al. Bioorg Med Chem Lett 2008, 18, 4872-4875.",
        "In vivo toxicity risk: compounds with logP above 3 and TPSA below 75 were about six times "
        "more likely to show toxicity in the authors' set. An association in one dataset, not a "
        "prediction for this molecule.")

    add("gsk_4_400", "GSK 4/400", [
        ("MW >= 400", mw < 400),
        ("logP >= 4", none_safe(logp, lambda v: v < 4)),
    ], "Gleeson MP. J Med Chem 2008, 51, 817-834.",
        "Developability: higher molecular weight and lipophilicity track with worse ADMET across "
        "a large dataset.")

    return out
