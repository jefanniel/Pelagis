"""Lot publication freezes the critic-graded card when one exists (W19)."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from apps.main_api.errors import InvalidLot
from apps.main_api.services.lots import LotService
from evals.fakes import InMemoryJobRepository, InMemoryPredictionRepository

GRADED = {"common_name": "Nila", "taste": "Rasa ringan", "sources": [{"source_id": "fao_en_niletilapia"}]}


class _Lots:
    def __init__(self):
        self.rows = {}

    def get_by_prediction(self, prediction_id):
        return next((l for l in self.rows.values() if l.prediction_id == prediction_id), None)

    def create_many(self, lots):
        self.rows.update({lot.id: lot for lot in lots})
        return lots


class _SyncKnowledge:
    def __init__(self):
        self.calls = 0

    def get_for_prediction(self, prediction_id):
        self.calls += 1
        raise AssertionError("the ungraded sync path must not run when a graded card exists")


def _publish(jobs, knowledge, **kwargs):
    predictions = InMemoryPredictionRepository()
    predictions.create("p1", "memory://p1", "species_nila", 0.9, [], "v")
    predictions.verify("p1", "species_nila", "confirmed")
    service = LotService(predictions, _Lots(), knowledge_service=knowledge, job_repo=jobs)
    return service.publish(prediction_id="p1", operator_id="op", quantity_kg=Decimal("10"),
                           starting_price_per_kg=Decimal("20000"), size_category="M", landing_point_id="lp1",
                           **kwargs)


def test_published_snapshot_is_the_graded_job_card():
    jobs = InMemoryJobRepository()
    jobs.create("p1", "p1", "species_nila")
    jobs.update("p1", status="completed", final_card=GRADED)
    knowledge = _SyncKnowledge()
    [lot] = _publish(jobs, knowledge)
    assert knowledge.calls == 0
    assert lot.knowledge_snapshot["taste"] == GRADED["taste"]
    assert lot.knowledge_snapshot["sources"] == GRADED["sources"]


def test_empty_fields_of_the_graded_card_come_from_the_reference_notes():
    from apps.main_api.services.reference_cards import REFERENCE

    jobs = InMemoryJobRepository()
    jobs.create("p1", "p1", "species_nila")
    jobs.update("p1", status="completed", final_card=GRADED)
    [lot] = _publish(jobs, _SyncKnowledge())
    card = lot.knowledge_snapshot
    # The sourced field is kept; only the empty ones are filled, and labelled.
    assert card["taste"] == GRADED["taste"]
    assert card["texture"] == REFERENCE["nila"][2]
    assert card["processing_methods"] == REFERENCE["nila"][3]
    assert any("catatan rujukan" in item and "rasa" not in item for item in card["limitations"])


def test_graded_card_for_another_species_is_not_published():
    jobs = InMemoryJobRepository()
    jobs.create("p1", "p1", "species_mujair")  # graded before a correction
    jobs.update("p1", status="completed", final_card=GRADED)

    class Fallback:
        calls = 0

        def get_for_prediction(self, prediction_id):
            Fallback.calls += 1
            raise RuntimeError("generation down")

    [lot] = _publish(jobs, Fallback())
    # The mujair card is never used; with generation down, the nila
    # fallback card is published instead.
    assert Fallback.calls == 1
    assert lot.knowledge_snapshot["taste"] != GRADED["taste"]
    assert lot.knowledge_snapshot["field_sources"]["taste"] == ["fao_en_niletilapia"]


def _graded_jobs():
    jobs = InMemoryJobRepository()
    jobs.create("p1", "p1", "species_nila")
    jobs.update("p1", status="completed", final_card=GRADED)
    return jobs


def test_a_catch_publishes_as_numbered_lots_sharing_one_card():
    lots = _publish(_graded_jobs(), _SyncKnowledge(), lot_count=3, auction_minutes=30)
    assert [(lot.batch_index, lot.batch_size) for lot in lots] == [(1, 3), (2, 3), (3, 3)]
    assert len({lot.id for lot in lots}) == len({lot.public_slug for lot in lots}) == 3
    card = lots[0].knowledge_snapshot
    assert card["taste"] == GRADED["taste"]
    assert all(lot.quantity_kg == Decimal("10") and lot.knowledge_snapshot == card for lot in lots)
    assert all((lot.auction_ends_at - lot.auction_starts_at).total_seconds() == 30 * 60 for lot in lots)


@pytest.mark.parametrize("kwargs", [{"auction_minutes": 45}, {"lot_count": 0}, {"lot_count": 51}])
def test_out_of_range_batch_or_duration_is_refused(kwargs):
    with pytest.raises(InvalidLot):
        _publish(_graded_jobs(), _SyncKnowledge(), **kwargs)



# --- landing time (agent plan decision 1) --------------------------------------

NOW = datetime(2026, 12, 19, 6, 0, tzinfo=timezone.utc)


def test_landing_time_is_stored_on_every_lot_of_the_catch():
    landed = NOW - timedelta(hours=3)
    lots = _publish(_graded_jobs(), _SyncKnowledge(), lot_count=2, landed_at=landed, now=NOW)
    assert [lot.landed_at for lot in lots] == [landed, landed]


def test_landing_time_is_optional():
    [lot] = _publish(_graded_jobs(), _SyncKnowledge(), now=NOW)
    assert lot.landed_at is None


@pytest.mark.parametrize("landed", [
    NOW + timedelta(minutes=6),         # in the future, beyond clock skew
    NOW - timedelta(hours=72, minutes=1),  # not a fresh catch
    datetime(2026, 12, 19, 5, 0),       # no timezone
])
def test_implausible_landing_time_is_refused(landed):
    with pytest.raises(InvalidLot):
        _publish(_graded_jobs(), _SyncKnowledge(), landed_at=landed, now=NOW)


def test_clock_skew_and_the_72_hour_edge_are_accepted():
    for landed in (NOW + timedelta(minutes=5), NOW - timedelta(hours=72)):
        [lot] = _publish(_graded_jobs(), _SyncKnowledge(), landed_at=landed, now=NOW)
        assert lot.landed_at == landed


# --- keyless publishing: the reference-notes card, labelled -----------------------

class _Species:
    def get_by_id(self, species_id):
        from apps.main_api.contracts import SpeciesRecord

        return SpeciesRecord(id=species_id, normalized_label=species_id.removeprefix("species_"),
                             common_name_id="Nila", scientific_name="Oreochromis niloticus",
                             taxonomic_rank="species", taxonomy_status="species", notes=None)


def _publish_without_key(species_id="species_nila", species_repo=None):
    """Publish as the route does when OPENCODE_GO_API_KEY is empty: card_llm
    returns None and the KnowledgeService refuses to generate."""
    from types import SimpleNamespace

    from pydantic import SecretStr

    from apps.main_api.services.card_llm import card_llm
    from apps.main_api.services.knowledge import KnowledgeService

    llm = card_llm(SimpleNamespace(llm=None), SimpleNamespace(opencode_go_api_key=SecretStr("")), None)
    assert llm is None
    predictions = InMemoryPredictionRepository()
    predictions.create("p1", "memory://p1", species_id, 0.9, [], "v")
    predictions.verify("p1", species_id, "confirmed")
    knowledge = KnowledgeService(prediction_repo=predictions, species_repo=species_repo or _Species(),
                                 knowledge_repo=object(), embedder=object(), llm=llm)
    service = LotService(predictions, _Lots(), knowledge_service=knowledge, job_repo=InMemoryJobRepository(),
                         species_repo=species_repo)
    return service.publish(prediction_id="p1", operator_id="op", quantity_kg=Decimal("10"),
                           starting_price_per_kg=Decimal("20000"), size_category="M", landing_point_id="lp1")


def test_publishing_without_a_key_uses_the_labelled_reference_card():
    from apps.main_api.services.generation import KnowledgeCard
    from apps.main_api.services.reference_cards import PARTLY_SOURCED_LIMITATION, REFERENCE

    [lot] = _publish_without_key(species_repo=_Species())
    card = lot.knowledge_snapshot
    assert lot.status == "active"
    assert card["limitations"] == [PARTLY_SOURCED_LIMITATION]
    assert card["field_sources"]["taste"] == ["fao_en_niletilapia"]
    assert card["texture"] == REFERENCE["nila"][2] and "texture" not in card["field_sources"]
    assert card["common_name"] == "Nila"
    assert card["scientific_name"] == "Oreochromis niloticus"
    KnowledgeCard.model_validate(card)  # the shape every card reader expects


def test_reference_card_without_a_species_repo_still_validates():
    from apps.main_api.services.generation import KnowledgeCard

    [lot] = _publish_without_key()
    KnowledgeCard.model_validate(lot.knowledge_snapshot)
    assert lot.knowledge_snapshot["taxonomy_status"] == "unverified"


def test_species_without_reference_notes_publishes_without_a_card():
    [lot] = _publish_without_key(species_id="species_unknownfish")
    assert lot.knowledge_snapshot is None


def test_seeded_cards_and_the_fallback_card_are_the_same_card():
    from apps.main_api.services.reference_cards import reference_card
    from scripts.seed_demo_lots import _snapshot

    assert _snapshot("nila", "Nila", "Oreochromis niloticus", "species") == reference_card(
        "species_nila", common_name="Nila", scientific_name="Oreochromis niloticus", taxonomy_status="species")


# --- publishing never waits long for Gemini ---------------------------------------------

class _TimedOut:
    def get_for_prediction(self, prediction_id):
        import httpx
        import openai

        raise openai.APITimeoutError(request=httpx.Request("POST", "https://llm.invalid/v1/chat/completions"))


def test_a_card_timeout_at_publish_publishes_the_reference_card():
    from apps.main_api.services.reference_cards import PARTLY_SOURCED_LIMITATION

    [lot] = _publish(InMemoryJobRepository(), _TimedOut())
    assert lot.status == "active" and lot.knowledge_snapshot["limitations"] == [PARTLY_SOURCED_LIMITATION]


def _settings(**env):
    from apps.main_api.config import MainSettings

    return MainSettings(database_url="postgresql://unused", gemini_api_key="g", **env)


def test_the_publish_card_client_has_a_short_timeout_and_no_retries():
    from apps.main_api.agent.llm import make_card_llm

    settings = _settings()
    assert settings.card_publish_timeout_seconds == 20.0
    publish = make_card_llm(settings, None, publishing=True)
    assert (publish.request_timeout, publish.max_retries) == (20.0, 0)
    job = make_card_llm(settings, "pelagis-card-1")  # the background card job keeps its normal timeout
    assert (job.request_timeout, job.max_retries) == (60.0, 2)
    custom = make_card_llm(_settings(card_publish_timeout_seconds=8), None, publishing=True)
    assert custom.request_timeout == 8.0


def test_on_the_gateway_the_publish_card_client_has_the_same_limits():
    from apps.main_api.agent.llm import make_card_llm

    settings = _settings(card_provider="openai_compatible", llm_api_key="a", llm_base_url="https://gw.invalid/v1",
                         llm_model="deepseek-v4.1-flash-1214")
    chat = make_card_llm(settings, None, publishing=True)
    assert (chat.primary.request_timeout, chat.primary.max_retries, chat.retries) == (20.0, 0, 0)
    assert chat.fallback.request_timeout == 20.0


def test_publishing_builds_the_card_client_with_the_publish_limits(monkeypatch):
    from types import SimpleNamespace

    from apps.main_api.api import lots as lots_api
    from apps.main_api.services import card_llm as card_llm_module

    seen = {}
    monkeypatch.setattr(card_llm_module, "card_llm",
                        lambda deps, settings, session_id, publishing=False: seen.setdefault("publishing", publishing))
    deps = SimpleNamespace(knowledge_repo=object(), embedder=object(), prediction_repo=None, species_repo=None,
                           lot_repo=None, landing_point_repo=None, image_store=None, llm=None)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(deps=deps, settings=_settings())))
    lots_api._service(request, publishing=True)
    assert seen == {"publishing": True}
