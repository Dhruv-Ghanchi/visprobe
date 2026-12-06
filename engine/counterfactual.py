"""Counterfactual twin engine: minimal semantic perturbation of an accepted scene.

Each generator implements `mutate(scene, rng)` changing exactly ONE parameter so that the ground truth flips
(bar promotion >=12% of axis range / value shift 15-25% / invoice qty / crate colour / forklift column /
one shelf cell / candidate swap). This module enforces the contract for every domain.
"""
from typing import Optional


def make_twin(gen, scene: dict, rng) -> Optional[dict]:
    twin = gen.mutate(scene, rng)
    if twin is None or str(twin["ground_truth"]) == str(scene["ground_truth"]) or not twin.get("mutation"):
        return None          # factory retries with a new seed; A is kept as a normal task if all attempts fail
    return twin
