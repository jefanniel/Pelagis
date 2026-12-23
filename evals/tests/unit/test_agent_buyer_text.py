"""Text the buyer reads has no em dash (docs/writing-style.md): the prompt says so, and code removes any left."""

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage

from apps.main_api.agent.drafting import draft_mandate
from apps.main_api.agent.runner import SYSTEM_PROMPT, run_event
from apps.main_api.agent.text import without_em_dash
from evals.tests.unit.test_agent_runner import SETTINGS, ScriptedLLM, _event, call, reply, repo  # noqa: F401

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 19, 5, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("text,plain", [
    ("Usulan Rp70.000/kg \u2014 menunggu persetujuan Anda.", "Usulan Rp70.000/kg, menunggu persetujuan Anda."),
    ("Harga naik\u2014lot lain lebih mahal.", "Harga naik, lot lain lebih mahal."),
    ("Menunggu lot baru \u2014", "Menunggu lot baru."),
    ("\u2014 Lot habis.", "Lot habis."),
    ("Tanpa tanda pisah.", "Tanpa tanda pisah."),
    ("Rentang 10\u201312 kg tetap.", "Rentang 10\u201312 kg tetap."),  # an en dash in a range stays
])
def test_an_em_dash_becomes_a_comma_or_a_period(text, plain):
    assert without_em_dash(text) == plain


def test_the_agent_prompt_forbids_em_dashes():
    assert "em dash" in SYSTEM_PROMPT


def test_stored_reason_and_buyer_messages_have_no_em_dash(repo):  # noqa: F811
    llm = ScriptedLLM([
        reply(call("propose_bid", {"lot_id": "a", "price_per_kg": 70000,
                                   "reason": "Lot 20 kg \u2014 usulan Rp70.000/kg, total Rp1.400.000."})),
        reply(call("finish_turn", {"action": "ask_user", "message_to_user": "Ada 1 usulan \u2014 mohon dicek.",
                                   "question": "Lanjut ke lot b \u2014 30 kg?"})),
    ])
    outcome = run_event(repo, SETTINGS, _event(repo), lambda run_id: (llm, {"provider": "eval", "model": "s"}),
                        now=lambda: NOW)
    [proposal] = repo.proposals("m1")
    assert "\u2014" not in proposal.reason and proposal.reason.startswith("Lot 20 kg, usulan")
    assert outcome.message_to_user == "Ada 1 usulan, mohon dicek."
    assert outcome.question == "Lanjut ke lot b, 30 kg?"
    finish = [s for s in repo.steps([outcome.run_id])[outcome.run_id] if s.tool_name == "finish_turn"][-1]
    assert "\u2014" not in str(finish.result)


def test_a_wait_reason_has_no_em_dash(repo):  # noqa: F811
    llm = ScriptedLLM([reply(call("finish_turn", {"action": "wait", "message_to_user": "Belum ada lot cocok.",
                                                  "wait_reason": "Lot b di atas batas \u2014 tunggu lot baru."}))])
    outcome = run_event(repo, SETTINGS, _event(repo), lambda run_id: (llm, {"provider": "eval", "model": "s"}),
                        now=lambda: NOW)
    assert "\u2014" not in outcome.message_to_user and "batas, tunggu" in outcome.message_to_user


def test_a_draft_note_has_no_em_dash():
    raw = {"species_id": "species_nila", "target_kg": 10, "max_price_per_kg": 40000, "budget_total": 400000,
           "deadline": "2026-12-25T12:00:00+07:00", "allow_substitutes": False,
           "note": "Jenis ikan jelas \u2014 tenggat dibaca sebagai 25 Desember."}
    llm = ScriptedLLM([AIMessage("", tool_calls=[{"name": "submit_mandate_draft", "args": raw, "id": "d"}])])
    species = [SimpleNamespace(id="species_nila", common_name_id="Nila", normalized_label="nila")]
    out = draft_mandate(llm, "nila 10 kg", species, datetime(2026, 12, 23, 1, 0, tzinfo=timezone.utc))
    assert "Jenis ikan jelas, tenggat dibaca sebagai 25 Desember." in out["warnings"]


# --- Indonesian names for our terms: "batas", never "cap" (docs/writing-style.md) ---

from apps.main_api.agent.text import buyer_text  # noqa: E402


@pytest.mark.parametrize("text,plain", [
    ("Usulan Rp72.500/kg, di bawah cap Rp85.000/kg.", "Usulan Rp72.500/kg, di bawah batas Rp85.000/kg."),
    ("Cap harga Rp85.000/kg masih jauh.", "Batas harga Rp85.000/kg masih jauh."),
    ("Masih di bawah CAP.", "Masih di bawah BATAS."),
    ("Target 50 kg belum tercapai, perlu mencapai 20 kg lagi.", "Target 50 kg belum tercapai, perlu mencapai 20 kg lagi."),
    ("Usulan bid Rp70.000/kg \u2014 di bawah cap.", "Usulan bid Rp70.000/kg, di bawah batas."),
])
def test_buyer_text_says_batas_not_cap_and_keeps_bid(text, plain):
    assert buyer_text(text) == plain


def test_the_agent_prompt_names_batas_for_cap():
    assert '"cap"' in SYSTEM_PROMPT and '"batas"' in SYSTEM_PROMPT


def test_stored_reason_and_messages_say_batas(repo):  # noqa: F811
    llm = ScriptedLLM([
        reply(call("propose_bid", {"lot_id": "a", "price_per_kg": 70000,
                                   "reason": "Usulan Rp70.000/kg, total Rp1.400.000, di bawah cap Rp85.000/kg."})),
        reply(call("finish_turn", {"action": "ask_user", "message_to_user": "Ada 1 usulan bid di bawah cap.",
                                   "question": "Naikkan cap?"})),
    ])
    outcome = run_event(repo, SETTINGS, _event(repo), lambda run_id: (llm, {"provider": "eval", "model": "s"}),
                        now=lambda: NOW)
    [proposal] = repo.proposals("m1")
    assert "di bawah batas Rp85.000/kg" in proposal.reason and "cap" not in proposal.reason
    assert (outcome.message_to_user, outcome.question) == ("Ada 1 usulan bid di bawah batas.", "Naikkan batas?")


def test_a_wait_reason_and_a_draft_note_say_batas(repo):  # noqa: F811
    llm = ScriptedLLM([reply(call("finish_turn", {"action": "wait", "message_to_user": "Belum ada lot cocok.",
                                                  "wait_reason": "Semua lot di atas cap."}))])
    outcome = run_event(repo, SETTINGS, _event(repo), lambda run_id: (llm, {"provider": "eval", "model": "s"}),
                        now=lambda: NOW)
    assert outcome.message_to_user.endswith("Semua lot di atas batas.")
    raw = {"species_id": "species_nila", "target_kg": 10, "max_price_per_kg": 40000, "budget_total": 400000,
           "deadline": "2026-12-25T12:00:00+07:00", "allow_substitutes": False, "note": "Cap harga dibaca 40 ribu."}
    draft = ScriptedLLM([AIMessage("", tool_calls=[{"name": "submit_mandate_draft", "args": raw, "id": "d"}])])
    species = [SimpleNamespace(id="species_nila", common_name_id="Nila", normalized_label="nila")]
    out = draft_mandate(draft, "nila 10 kg", species, datetime(2026, 12, 23, 1, 0, tzinfo=timezone.utc))
    assert "Batas harga dibaca 40 ribu." in out["warnings"]
