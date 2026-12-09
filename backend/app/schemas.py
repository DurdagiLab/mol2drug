from typing import Literal, Optional
from pydantic import BaseModel, Field

SourceMode = Literal["paper", "hand_drawn", "manual_edit"]


class UncertainFeature(BaseModel):
    target_type: Literal["atom", "bond", "stereo"]
    label: str
    # Stable machine-readable id, as on Issue: the client localises by code and falls back to
    # `reason`. Without it the reason reaches a Turkish screen in English, which is where it was
    # found.
    reason_code: Literal["LOW_ATOM_CONFIDENCE", "LOW_BOND_CONFIDENCE"] = "LOW_ATOM_CONFIDENCE"
    reason: str  # English fallback
    confidence: float = Field(..., ge=0.0, le=1.0)
    suggested_fix: Optional[str] = None
    # Indices refer to the atoms/bonds of the structure parsed from `molfile`.
    # They are only honoured when the OCSR service returns a molfile (see chemistry.py).
    atom_indices: list[int] = []
    bond_indices: list[int] = []


class Issue(BaseModel):
    code: str  # stable machine-readable id; UI localises by code
    severity: Literal["error", "warning", "info"]
    message: str  # English fallback
    atom_indices: list[int] = []


AgreementTier = Literal["agreed", "skeleton_only", "disagreed", "single", "none"]


class EngineReading(BaseModel):
    """What one OCSR engine read.

    Every image is read by more than one engine. This is each engine's own answer, kept separate
    so a disagreement can be shown rather than resolved behind the user's back.
    """

    engine: str
    smiles: str
    # Passed the comparability gate: parses, no R-groups, big enough, not a repetition artefact.
    # It says the reading can be compared, NOT that it is correct.
    valid: bool
    reason: Optional[str] = None  # why it could not take part, when it could not
    inchikey: Optional[str] = None
    skeleton: Optional[str] = None  # InChIKey first block: connectivity without stereochemistry
    # The engine's own score, where it produced one. MolNexTR reports no molecule-level score and
    # the field stays null rather than being filled in. It is not calibrated and is not a verdict.
    confidence: Optional[float] = None
    # Depictions are attached only when the engines disagree, which is the only time a second
    # structure is drawn.
    svg: Optional[str] = None
    svg_light: Optional[str] = None


class OCSRAgreement(BaseModel):
    """Whether independently trained engines read the same structure.

    This replaces the model's own confidence score as the signal shown to the user. On real
    journal figures that score ran backwards — correct readings scored 0.301 and 0.386 while a
    reading that invented a propane chain scored 0.579 — so no threshold on it was defensible.
    Agreement is not a probability either, and is never presented as one: `agreed` means two
    independent readings matched, which is evidence, not proof. See docs/OCSR-CONSENSUS.md.
    """

    tier: AgreementTier
    engines_ran: list[str] = []
    engines_valid: list[str] = []


class StructuralAlert(BaseModel):
    """A published substructure filter that matched. A flag for review, never a verdict.

    Marketed drugs match these routinely (aspirin matches Brenk's `phenol_ester`), so the client
    must show the catalogue and what it was derived for alongside the name, and must not aggregate
    alerts into a score or a safety rating. There is deliberately no severity field.

    What each catalogue was built for is the same for every entry in it, so it lives in the client
    where it can be translated, rather than being repeated here per alert.
    """

    name: str  # the filter's own name, e.g. "phenol_ester"
    catalog: str  # PAINS | Brenk | NIH
    reference: Optional[str] = None  # citation for the set
    # Indices into the depicted structure. Empty when the structure has several fragments, because
    # the alert was then matched against the parent and the indices would point at the wrong atoms.
    atom_indices: list[int] = []


class RuleResult(BaseModel):
    """One published rule's verdict. `passed` is None when a needed property is undefined.

    Rules are reported individually with their citation and scope and are never combined into a
    score: they were derived for different purposes and disagree on purpose.
    """

    id: str
    name: str
    passed: Optional[bool] = None
    detail: str
    citation: str
    scope: str


class PhysicochemicalProperties(BaseModel):
    """Exact counts are always present; model-derived values are None outside the fitted domain.

    None here means "this model does not cover this structure", never "zero" and never "unknown
    but probably fine". See chemistry._DESCRIPTOR_ELEMENTS.
    """

    # --- exact for any element: composition and graph counts ---
    formula: str
    molecular_weight: float
    exact_mass: float
    hbd: int  # Lipinski definition: N-H + O-H count
    hba: int  # Lipinski definition: N + O count
    # RDKit's strict definition: non-ring single bonds between non-terminal heavy atoms,
    # excluding amide C-N and other conjugated cases. PubChem's looser count differs by
    # 1-2 for esters and anilides (aspirin: 2 here, 3 at PubChem). Veber's rule is
    # evaluated with this same strict count.
    rotatable_bonds: int
    heavy_atom_count: int
    ring_count: int
    aromatic_ring_count: int
    heterocycle_count: int
    formal_charge: int
    # Lovering's "escape from flatland" measure: fraction of carbons that are sp3.
    fraction_csp3: float
    defined_stereocentres: int
    undefined_stereocentres: int
    # --- fitted models: only for H/C/N/O/F/P/S/Cl/Br/I structures ---
    crippen_logp: Optional[float] = None  # Wildman-Crippen logP (NOT BioByte ClogP)
    crippen_mr: Optional[float] = None  # Wildman-Crippen molar refractivity
    tpsa: Optional[float] = None  # Ertl TPSA, N/O polar surface only (S/P excluded)
    qed: Optional[float] = None
    # Ertl & Schuffenhauer synthetic accessibility, 1 (easy) to 10 (hard). A fragment-frequency
    # heuristic trained on PubChem, not a route prediction: it says how unusual the substructures
    # are, not whether a synthesis exists.
    sa_score: Optional[float] = None


class MoleculeAnalysisResponse(BaseModel):
    # True only when the structure is both chemically sound and usable. It is False for a parse
    # failure, a valence or kekulisation error, an over-long or over-large input, and for a model
    # reading that does not look like a drawing of one molecule (IMPLAUSIBLE_READING). Read the
    # issue codes for which of those applies.
    is_chemically_valid: bool
    is_mock: bool = False
    source_mode: SourceMode
    raw_smiles: str
    canonical_smiles: Optional[str] = None  # as drawn, incl. counter-ions
    parent_smiles: Optional[str] = None  # largest organic fragment; properties refer to this
    fragment_count: int = 0
    inchi: Optional[str] = None
    inchikey: Optional[str] = None
    mol_block: Optional[str] = None
    svg: Optional[str] = None  # 2D depiction for DARK UI (light strokes), problem atoms highlighted
    svg_light: Optional[str] = None  # same depiction for LIGHT UI (dark strokes)
    # Raw model score when the OCSR service supplies one. NOT a calibrated probability, measured
    # not to separate correct from incorrect readings on real figures, and deliberately not shown
    # in the app. Carried because the measurement scripts compare it against `agreement`.
    # None for manual edits (a human assertion is not a model confidence).
    overall_confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    # Whether independently trained OCSR engines read the same structure, and what each of them
    # read. None for manual edits and typed SMILES: there is no reading to agree about.
    agreement: Optional[OCSRAgreement] = None
    readings: list[EngineReading] = []
    # Which engine produced the structure described above. Set on a scan; the app overwrites it
    # when the engines disagreed and the user picked a different engine's reading, so a saved
    # analysis always says whose reading it describes.
    read_by: Optional[str] = None
    uncertain_features: list[UncertainFeature] = []
    issues: list[Issue] = []
    properties: Optional[PhysicochemicalProperties] = None
    # Empty list = nothing matched. Withheld (and `alerts_screened` False) when the structure is
    # incomplete, because a wildcard atom matches substructures it has no business matching.
    alerts: list[StructuralAlert] = []
    alerts_screened: bool = False
    # Published rules, each with its own verdict and citation. Empty when no descriptors could be
    # computed. Never aggregated into a single score.
    rules: list[RuleResult] = []


class ValidateSmilesRequest(BaseModel):
    smiles: str = Field(..., min_length=1, max_length=2000)
    # Where the structure came from. Defaults to a human assertion, which is what a typed SMILES
    # is. The app sends the original mode when the structure is one OCSR engine's reading that the
    # user picked over another's: that record was read from a figure, and calling it a manual edit
    # would misdescribe its provenance in the saved analysis and the report.
    source_mode: Optional[SourceMode] = None


class SimilarNeighbour(BaseModel):
    name: str
    smiles: str
    inchikey: str
    source_id: str
    similarity: float = Field(..., ge=0.0, le=1.0)  # Tanimoto on ECFP4, 2048 bits


class SimilarityResponse(BaseModel):
    """Nearest reference compounds and the query's place on the fitted map.

    `point` and the reference cloud share one coordinate system that was fitted once, offline, so
    two molecules can be compared with each other and with earlier runs. The axes carry no units:
    only neighbourhood means anything.
    """

    available: bool  # False when the server has no reference set; the feature is absent, not empty
    fingerprint: str = "Morgan/ECFP4 radius 2, 2048 bits, chirality not encoded"
    similarity_measure: str = "Tanimoto"
    matched_on: str = "largest organic fragment, neutralised"
    neighbours: list[SimilarNeighbour] = []
    point: Optional[tuple[float, float]] = None
    reference: dict = {}  # provenance: source, release, licence, embedding parameters


class ReferenceMapResponse(BaseModel):
    """The static reference cloud. Cache it on the client; it only changes when the set is rebuilt."""

    available: bool
    points: list[list[float]] = []
    reference: dict = {}
