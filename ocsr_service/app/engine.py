"""The OCSR engines, behind one interface.

Two models read every image: MolScribe and MolNexTR. They were trained separately and their
answers are compared rather than trusted (see `consensus.py` for the measurement that forced
this). Both are PyTorch, both pin the same `timm==0.4.12` / `albumentations==1.1.0` /
`OpenNMT-py==2.2.0` versions, so they share one process and one environment — there is no second
container here. DECIMER, the planned third, cannot: it pins TensorFlow versions that drag numpy
and protobuf backwards and sets CUDA_VISIBLE_DEVICES at import, so it gets a container of its own.

Each engine normalises its own output to MolScribe's shape, so `contract.py` has one format to
map and the difference between the models stops at this file.

Licences, recorded because the app states what it used: MolScribe is MIT; MolNexTR is Apache-2.0
(code and the HuggingFace weights repo; the Zenodo deposit of the same weights is CC BY 4.0).
Both permit commercial use with attribution, which the app's about screen carries.
"""
import logging
import os
import threading
from typing import Any, Optional

import numpy as np

from app.devices import select_device

log = logging.getLogger("ocsr.engine")

MOLSCRIBE = "molscribe"
MOLNEXTR = "molnextr"


class TorchEngine:
    """Shared machinery: lazy build, device selection, one inference at a time, CPU fallback.

    The lock is not optional. Neither model documents thread safety and both carry decoder state
    across the forward pass; the service also holds a semaphore so that two requests cannot
    oversubscribe MPS memory, but an engine must be safe on its own terms.
    """

    name = "base"

    def __init__(self, ckpt_path: str = "", device_pref: str = "auto") -> None:
        self.ckpt_path = ckpt_path.strip()
        self.device_pref = device_pref
        self.device: Optional[str] = None
        self._primary: Any = None
        self._cpu: Any = None
        self._lock = threading.Lock()

    # --- to be provided by each model ---------------------------------------------------

    def _build(self, device: str) -> Any:
        raise NotImplementedError

    def _run(self, model: Any, rgb: np.ndarray) -> dict:
        """Run the model and return its output already in MolScribe's key names."""
        raise NotImplementedError

    # --- shared -------------------------------------------------------------------------

    def load(self) -> None:
        # Let PyTorch silently run MPS-unsupported ops on CPU. Must be set before torch is imported.
        os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
        import torch

        self.device = select_device(self.device_pref, torch)
        log.info("Loading %s on %s", self.name, self.device)
        self._primary = self._build(self.device)

    @property
    def loaded(self) -> bool:
        return self._primary is not None

    def predict(self, rgb: np.ndarray) -> tuple[dict, list[str]]:
        """Returns (raw output in MolScribe's shape, warnings). Falls back to CPU if the
        accelerator fails."""
        warnings: list[str] = []
        with self._lock:
            try:
                return self._run(self._primary, rgb), warnings
            except Exception as exc:
                if self.device == "cpu":
                    raise
                log.warning("Inference failed on %s (%s); retrying on CPU",
                            self.device, type(exc).__name__)
                if self._cpu is None:
                    self._cpu = self._build("cpu")
                # `token:payload`, never prose. Every warning in this service reaches the app as
                # an info note, and the app translates it by token — so an English sentence here
                # would arrive untranslated in front of a Turkish user. See contract.to_contract.
                warnings.append(f"device_fallback_cpu:{self.device}")
                return self._run(self._cpu, rgb), warnings


class MolScribeEngine(TorchEngine):
    """Qian et al., J Chem Inf Model 2023. MIT. Weights: yujieq/MolScribe on HuggingFace."""

    name = MOLSCRIBE

    def _build(self, device: str) -> Any:
        import torch  # noqa: WPS433 (lazy)
        from molscribe import MolScribe

        ckpt = self.ckpt_path
        if not ckpt:
            from huggingface_hub import hf_hub_download

            ckpt = hf_hub_download("yujieq/MolScribe", "swin_base_char_aux_1m.pth")
        return MolScribe(ckpt, device=torch.device(device))

    @staticmethod
    def _run(model: Any, rgb: np.ndarray) -> dict:
        # Already the reference shape: smiles / molfile / atoms / bonds / confidence.
        return model.predict_image(rgb, return_atoms_bonds=True, return_confidence=True)


class MolNexTREngine(TorchEngine):
    """Chen et al., J Cheminform 2024. Apache-2.0. Weights: CYF200127/MolNexTR on HuggingFace.

    The package's own `MolNexTRSingleton` is deliberately not used: it does its own hardware
    detection and its own silent CPU fallback, which would take the device decision away from this
    service and hide a fallback that belongs in the response. The underlying `molnextr` class is
    instantiated directly instead, and the bookkeeping stays in `TorchEngine` where MolScribe's
    already is.

    Importing the package pulls in its vendored Indigo binding, but only the class — the native
    library is loaded when `Indigo()` is constructed, which the inference path never does. (Just
    as well: the repository ships Indigo binaries for Linux x64 only, and pip does not install
    even those, since `package_data` does not reach `indigo/lib/`.)
    """

    name = MOLNEXTR

    def _build(self, device: str) -> Any:
        import torch  # noqa: WPS433 (lazy)
        from MolNexTR.model import molnextr

        ckpt = self.ckpt_path
        if not ckpt:
            from huggingface_hub import hf_hub_download

            ckpt = hf_hub_download(
                "CYF200127/MolNexTR", "molnextr_best.pth", repo_type="dataset")
        return molnextr(ckpt, torch.device(device))

    @staticmethod
    def _run(model: Any, rgb: np.ndarray) -> dict:
        raw = model.predict_image(rgb, return_atoms_bonds=True, return_confidence=True)
        return _molnextr_to_reference_shape(raw)


def _molnextr_to_reference_shape(raw: dict) -> dict:
    """Rename MolNexTR's output keys to MolScribe's, and nothing else.

    MolNexTR reports per-atom and per-bond scores but no molecule-level score, so no top-level
    `confidence` is emitted. That absence is the honest answer and is carried through: inventing
    one (1.0, or the mean of the atom scores) would put a number on the screen that no model
    produced.

    The keys below were confirmed against the loaded checkpoint on 2026-12-03, not just read from
    the source: `predicted_smiles`, `predicted_molfile`, `atom_sets`, `bond_sets`, with
    `atom_symbol`/`coords`/`confidence` and `bond_type`/`endpoints`/`confidence` inside them. The
    same run established that these atoms are in a different order from that molfile, so
    `contract.molfile_aligned` rejects the pair and the geometry never leaves the service. Read
    the note there before trying to "fix" the rejection.
    """
    out: dict[str, Any] = {
        "smiles": (raw.get("predicted_smiles") or "").strip(),
        "molfile": raw.get("predicted_molfile") or "",
    }

    atoms = []
    for a in raw.get("atom_sets") or []:
        coords = a.get("coords") or (None, None)
        atom: dict[str, Any] = {"atom_symbol": a.get("atom_symbol", "?")}
        if len(coords) == 2 and coords[0] is not None:
            atom["x"], atom["y"] = coords[0], coords[1]
        if isinstance(a.get("confidence"), (int, float)):
            atom["confidence"] = float(a["confidence"])
        atoms.append(atom)
    out["atoms"] = atoms

    bonds = []
    # The README spells this key `bonds_sets`; the code writes `bond_sets`. Accept either, so a
    # future release that fixes the typo does not silently drop every bond.
    for b in (raw.get("bond_sets") or raw.get("bonds_sets") or []):
        ends = b.get("endpoints") or []
        if len(ends) != 2:
            continue
        bond: dict[str, Any] = {
            "bond_type": b.get("bond_type", "single"),
            "endpoint_atoms": [int(ends[0]), int(ends[1])],
        }
        if isinstance(b.get("confidence"), (int, float)):
            bond["confidence"] = float(b["confidence"])
        bonds.append(bond)
    out["bonds"] = bonds
    return out


ENGINES: dict[str, type[TorchEngine]] = {
    MOLSCRIBE: MolScribeEngine,
    MOLNEXTR: MolNexTREngine,
}

# Order matters twice: the first engine listed is the one whose reading is shown (see
# `consensus.primary`), and the vote output is ordered by it so responses are reproducible.
DEFAULT_ENGINES = f"{MOLSCRIBE},{MOLNEXTR}"


def configured_engines(spec: Optional[str] = None) -> list[str]:
    spec = (spec if spec is not None else os.getenv("OCSR_ENGINES", DEFAULT_ENGINES)) or ""
    names = [n.strip().lower() for n in spec.split(",") if n.strip()]
    if not names:
        raise ValueError("OCSR_ENGINES is empty; at least one engine is required.")
    unknown = [n for n in names if n not in ENGINES]
    if unknown:
        raise ValueError(f"Unknown OCSR engine(s): {unknown}. Known: {sorted(ENGINES)}")
    seen: list[str] = []
    for n in names:  # keep order, drop repeats
        if n not in seen:
            seen.append(n)
    return seen


def build_engine(name: str, device_pref: str = "auto") -> TorchEngine:
    ckpt = os.getenv(f"{name.upper()}_CKPT", "")
    return ENGINES[name](ckpt, device_pref)
