import pytest
from pydantic import ValidationError

from app.config.categories import Category
from app.schemas.analysis import CategoryReadiness, Readiness


def test_readiness_rounds_and_keeps_blockers():
    readiness = Readiness(
        resolved_categories=8, total_applicable_categories=9, score=89,
        categories=[
            CategoryReadiness(category=category, applicable=True, resolved=index < 8, reason="Evaluated.")
            for index, category in enumerate(Category)
        ],
        blocker_ids=["acceptance"],
    )
    assert readiness.blocker_ids == ["acceptance"]


def test_readiness_is_null_without_applicable_categories():
    data = dict(resolved_categories=0, total_applicable_categories=0, categories=[], blocker_ids=[])
    assert Readiness(**data, score=None).score is None
    with pytest.raises(ValidationError, match="counts and score"):
        Readiness(**data, score=100)


def test_score_must_match_category_results(analysis_payload):
    analysis_payload["readiness"]["score"] = 100
    with pytest.raises(ValidationError, match="counts and score"):
        Readiness.model_validate(analysis_payload["readiness"])


def test_srs_example_rounds_two_of_six_to_33():
    categories = [
        CategoryReadiness(category=category, applicable=True, resolved=index < 2, reason="Evaluated.")
        for index, category in enumerate(list(Category)[:6])
    ]
    readiness = Readiness(
        resolved_categories=2, total_applicable_categories=6, score=33,
        categories=categories, blocker_ids=[],
    )
    assert readiness.score == 33
