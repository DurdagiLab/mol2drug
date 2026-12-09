"""Similarity search and the chemical-space projection.

The properties worth protecting here are the ones v1 got wrong: the map must be *fitted once* so a
molecule lands in the same place every time, and query and reference must be reduced the same way
so a salt does not look like a different compound from its own free acid.

These tests skip when no reference set has been built, because the feature is optional: the server
reports it as unavailable rather than inventing neighbours.
"""
import numpy as np
import pytest
from rdkit import Chem

from app import similarity as S

pytestmark = pytest.mark.skipif(not S.available(), reason="no reference set built")

ASPIRIN = "CC(=O)Oc1ccccc1C(=O)O"
IBUPROFEN = "CC(C)Cc1ccc(cc1)C(C)C(=O)O"
IBUPROFEN_SODIUM = "CC(C)Cc1ccc(cc1)C(C)C(=O)[O-].[Na+]"
CAFFEINE = "Cn1cnc2c1c(=O)n(C)c(=O)n2C"


def fp(smiles: str) -> np.ndarray:
    return S.fingerprint(S.parent_of(Chem.MolFromSmiles(smiles)))


def test_a_drug_in_the_set_is_its_own_nearest_neighbour():
    top = S.neighbours(fp(ASPIRIN), 1)[0]
    assert top.similarity == 1.0 and "ASPIRIN" in top.name.upper()


def test_neighbours_are_chemically_related():
    # Caffeine's neighbours should be xanthines, not an arbitrary slice of the set.
    names = " ".join(n.name.upper() for n in S.neighbours(fp(CAFFEINE), 5))
    assert any(x in names for x in ("PHYLLINE", "THEO", "XANTHINE", "CAFFEINE"))


def test_similarity_is_sorted_and_bounded():
    sims = [n.similarity for n in S.neighbours(fp(ASPIRIN), 10)]
    assert sims == sorted(sims, reverse=True)
    assert all(0.0 <= s <= 1.0 for s in sims)


def test_salt_and_free_acid_are_the_same_compound_for_matching():
    # Without neutralisation the carboxylate has its own InChIKey, so the same drug appears twice
    # in the reference set and reports 0.72 similarity to itself.
    assert [n.inchikey for n in S.neighbours(fp(IBUPROFEN), 3)] == \
           [n.inchikey for n in S.neighbours(fp(IBUPROFEN_SODIUM), 3)]
    assert S.project(fp(IBUPROFEN)) == S.project(fp(IBUPROFEN_SODIUM))


def test_projection_is_stable_for_the_same_molecule():
    # The defect this guards: v1 refit t-SNE per request, so a molecule moved between runs.
    first = S.project(fp(ASPIRIN))
    assert first is not None
    assert first == S.project(fp(ASPIRIN)) == S.project(fp(ASPIRIN))


def test_projection_lands_inside_the_reference_cloud():
    pts = np.array(S.reference_points())
    x, y = S.project(fp(ASPIRIN))
    pad = 0.25 * (pts.max(axis=0) - pts.min(axis=0))
    assert (pts[:, 0].min() - pad[0]) <= x <= (pts[:, 0].max() + pad[0])
    assert (pts[:, 1].min() - pad[1]) <= y <= (pts[:, 1].max() + pad[1])


def test_similar_molecules_project_closer_than_dissimilar_ones():
    import math

    def dist(a, b):
        pa, pb = S.project(fp(a)), S.project(fp(b))
        return math.dist(pa, pb)

    # Ibuprofen vs ibufenac (same scaffold) should be nearer than ibuprofen vs caffeine.
    assert dist(IBUPROFEN, "CC(C)Cc1ccc(cc1)CC(=O)O") < dist(IBUPROFEN, CAFFEINE)


def test_reference_reports_its_own_provenance():
    meta = S.describe()
    assert meta["available"] and meta["count"] > 100
    assert meta["similarity"] == "Tanimoto"
    assert meta["embedding"]["neighbors"] == "exact"
    assert "licence" in meta["source"] or meta["source"]["kind"] == "file"


def test_counts_line_up():
    assert len(S.reference_points()) == S.describe()["count"]
