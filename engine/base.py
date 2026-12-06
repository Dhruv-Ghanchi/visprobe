"""Generator contract + deterministic RNG helpers.

Flow for every task (ground-truth-first):
  build_scene(rng)  -> pure-python scene dict incl. question + ground truth (NO rendering libs touched)
  render(scene)     -> (PIL.Image, [Box])  exact pixel boxes of every text/object
  AuditGate.verify  -> accept, or retry with seed + 7919*attempt (max 5)
"""
from __future__ import annotations
import copy, hashlib, io, os
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional, Tuple
import numpy as np

W, H = 1024, 768
MAX_RETRIES = 5
RETRY_PRIME = 7919
FONT_PATH = os.path.join(os.path.dirname(__import__("matplotlib").__file__), "mpl-data", "fonts", "ttf", "DejaVuSans.ttf")
FONT_BOLD = FONT_PATH.replace("DejaVuSans.ttf", "DejaVuSans-Bold.ttf")


def derive_seed(*parts: Any) -> int:
    h = hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()
    return int(h[:8], 16) % (2 ** 31 - 1)


def make_rng(seed: int) -> np.random.Generator:
    return np.random.default_rng(seed)


def png_bytes(img) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=False)  # Pillow writes no timestamps -> byte-stable
    return buf.getvalue()


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


@dataclass
class Box:
    id: str
    kind: str                 # text | object | occluder | decor
    bbox: List[float]         # x1, y1, x2, y2 (pixels, top-left origin)
    z: int = 0
    font_px: Optional[float] = None
    label: Optional[str] = None
    opaque: bool = True

    def to_dict(self):
        return asdict(self)


def pick(rng, seq):
    return seq[int(rng.integers(len(seq)))]


def r1(x: float) -> float:
    return float(round(float(x), 1))


class BaseGenerator:
    domain = "base"
    task_types: Dict[str, List[str]] = {}

    def build_scene(self, rng, difficulty: str, unanswerable: bool = False) -> Dict[str, Any]:
        raise NotImplementedError

    def render(self, scene: Dict[str, Any]):
        raise NotImplementedError

    def mutate(self, scene: Dict[str, Any], rng) -> Optional[Dict[str, Any]]:
        """Counterfactual: change exactly one parameter so the ground truth flips."""
        raise NotImplementedError

    def close(self):
        pass

    # shared helper so every scene has the same contract
    @staticmethod
    def finalize(scene, *, task_type, question, answer_type, gt, tolerance=0.0, options=None,
                 targets=None, perception_prompt="", perception_values=None, reasoning_prompt=""):
        scene.update(dict(task_type=task_type, question=question, answer_type=answer_type,
                          ground_truth=str(gt), tolerance=tolerance, options=options,
                          evidence=dict(target_entities=targets or [], perception_prompt=perception_prompt,
                                        perception_values=perception_values or {},
                                        reasoning_prompt=reasoning_prompt)))
        return scene


def clone(scene):
    return copy.deepcopy(scene)
