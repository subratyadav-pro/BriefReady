import json
from pathlib import Path

import pytest


@pytest.fixture
def sample_requests():
    path = Path(__file__).parent / "fixtures" / "sample_requests.json"
    return {item["id"]: item["request_text"] for item in json.loads(path.read_text(encoding="utf-8"))}


@pytest.fixture
def analysis_payload(sample_requests):
    text = sample_requests["commerce"]
    quote = "online payments"
    start = text.index(quote)
    return {
        "analysis_id": "commerce-demo",
        "revision": 1,
        "sources": [{"source_id": "original-1", "kind": "original", "text": text}],
        "requirements": [
            {
                "id": "payments",
                "category": "functional_features",
                "requirement": "Support online payments",
                "status": "confirmed",
                "evidence": [{
                    "source_id": "original-1", "quote": quote,
                    "start": start, "end": start + len(quote),
                }],
                "reason": "The request explicitly asks for online payments.",
                "critical": False,
                "review_status": "pending",
                "origin": "extracted",
            },
            {
                "id": "deadline",
                "category": "timeline",
                "requirement": "Agree on a delivery deadline",
                "status": "unclear",
                "evidence": [],
                "reason": "ASAP does not specify a date.",
                "critical": True,
                "review_status": "pending",
                "origin": "extracted",
            },
        ],
        "questions": [{
            "id": "question-1", "requirement_id": "deadline",
            "text": "What delivery date should we agree on?", "priority": "critical",
        }],
        "readiness": {
            "resolved_categories": 1,
            "total_applicable_categories": 2,
            "score": 50,
            "categories": [
                {"category": "functional_features", "applicable": True, "resolved": True,
                 "reason": "Online payments are confirmed."},
                {"category": "timeline", "applicable": True, "resolved": False,
                 "reason": "Delivery date is unresolved."},
            ],
            "blocker_ids": ["deadline"],
        },
        "brief": "Deliver an e-commerce website with online payments.",
        "checklist": [{"requirement_id": "payments", "text": "Provide online payments."}],
        "warnings": [],
    }
