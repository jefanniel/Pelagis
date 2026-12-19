"""The recheck and double-approval evals against a real PostgreSQL."""

import os

import pytest

from evals.agent import recheck

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not os.environ.get("PELAGIS_DATABASE_URL"), reason="needs PELAGIS_DATABASE_URL"),
]


def test_every_recheck_failure_code_is_returned_correctly_in_postgres():
    selected = {"postgres": recheck.backends()["postgres"]}
    report = recheck.run_recheck(selected)
    assert report["wrong"] == [], [r for r in report["results"] if not r["correct"]]


def test_concurrent_double_approval_places_exactly_one_bid_every_time():
    selected = {"postgres": recheck.backends()["postgres"]}
    report = recheck.run_double_approval(selected, trials=3, threads=8)
    assert report["correct"] == report["trials"], report["results"]
