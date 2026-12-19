import json

import pytest

from backend.api.contracts import read_json, validate, validate_references
from backend.tests.test_contracts import score_if_valid
from benchmarks.generate import disrupt, generate
from benchmarks.greedy import greedy
from benchmarks.run import run_case


@pytest.mark.parametrize("size", [50, 100, 200, 400])
def test_paired_snapshots_and_witnesses(size):
    low, witness = generate(size, 17, "low")
    high, same = generate(size, 17, "high")
    assert low["guests"] == high["guests"] and low["tables"] == high["tables"]
    assert low["constraints"] == high["constraints"][:len(low["constraints"])]
    assert same == witness
    assert json.dumps(generate(size, 17, "high")[0]) == json.dumps(high)
    for scenario, seats in [(high, same), disrupt(high, same)]:
        validate("Scenario", scenario)
        validate_references(scenario)
        assert score_if_valid(scenario, seats) is not None


def test_greedy_shortfall_is_partial():
    scenario = read_json("datasets/fixtures/insufficient-capacity.json")
    status, seats = greedy(scenario)
    assert status == "PARTIAL" and len(seats) == 1


def test_runner_compares_identical_inputs():
    rows = list(run_case(20, 17, "low", 5))
    assert len(rows) == 4
    for left, right in (rows[:2], rows[2:]):
        assert left["algorithm"] == "greedy" and right["algorithm"] == "cp-sat"
        assert left["snapshotSHA256"] == right["snapshotSHA256"]
        assert right["valid"]
