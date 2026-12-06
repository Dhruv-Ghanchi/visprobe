import os, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_tmp = tempfile.mkdtemp(prefix="vp_test_")
os.environ["VISPROBE_DB"] = os.path.join(_tmp, "test.db")
open(os.environ["VISPROBE_DB"], "w").close()      # empty DB (do not import the shipped benchmark results)
os.environ["VISPROBE_BENCHMARK_DB"] = os.path.join(_tmp, "no_benchmark.db")
os.environ["VLM_PACING_S"] = "0"
os.environ["OPENROUTER_DISCOVERY"] = "0"           # offline tests never touch the network
import pytest
from engine.factory import GENERATORS


@pytest.fixture(scope="session")
def gens():
    g = {k: v() for k, v in GENERATORS.items()}
    yield g
    for x in g.values():
        x.close()


@pytest.fixture(scope="session")
def outdir():
    return tempfile.mkdtemp(prefix="vp_out_")
