# \backend\tests\test_units.py

# backend/tests/test_units.py
from types import SimpleNamespace

from app.services.eligibility import (
    best_title_match,
    rule_eligibility,
    title_similarity,
)
from app.services.preparation import check_grounding
from app.services.text_utils import (
    canonical_url,
    dedupe_key,
    extract_years,
    html_to_text,
    normalize_skill,
    skill_in_text,
)


def job(**kw):
    base = {"title": "Backend Engineer", "location": "", "remote": None, "description": "",
                "location_restrictions": [], "company": "Acme"}
    return SimpleNamespace(**{**base, **kw})


def test_html_to_text_handles_escaped_html():
    assert "Hello" in html_to_text("&lt;p&gt;Hello &amp; welcome&lt;/p&gt;")


def test_canonical_url_strips_tracking():
    assert canonical_url("https://www.Example.com/jobs/1/?utm_source=x#top") == "example.com/jobs/1"
    assert canonical_url("https://boards.x.com/a?gh_jid=42&utm=1") == "boards.x.com/a?gh_jid=42"


def test_dedupe_key_ignores_company_suffix_and_case():
    assert dedupe_key("Backend Engineer", "Acme Inc.") == dedupe_key("backend  engineer", "ACME")
    assert dedupe_key("Backend Engineer", "") is None


def test_skill_aliases():
    assert normalize_skill("Postgres") == "postgresql"
    assert skill_in_text("kubernetes", "we use k8s daily")
    assert not skill_in_text("java", "javascript only")


def test_extract_years():
    assert extract_years("Requires 5+ years of experience in Python") == 5.0
    assert extract_years("No numbers here") is None


def test_title_matching_with_synonyms():
    assert title_similarity("Senior Backend Software Engineer (Python)", "Software Engineer") == 1.0
    assert title_similarity("Backend Engineer", "Backend Developer") == 1.0
    assert title_similarity("Marketing Manager", "Backend Developer") < 0.5
    score, target = best_title_match("Data Analyst", ["Backend Developer", "Data Analyst"])
    assert target == "Data Analyst" and score == 1.0


def test_eligibility_structured_restrictions():
    assert rule_eligibility(job(location_restrictions=["United States"]), "Sri Lanka")[0] is False
    assert rule_eligibility(job(location_restrictions=["Worldwide"]), "Sri Lanka")[0] is True
    assert rule_eligibility(job(location_restrictions=["India", "Sri Lanka"]), "Sri Lanka")[0] is True


def test_eligibility_text_rules():
    assert rule_eligibility(job(description="This role is US only."), "Sri Lanka")[0] is False
    assert rule_eligibility(job(description="Must be authorized to work in the United States"), "Sri Lanka")[0] is False
    assert rule_eligibility(job(location="Berlin", remote=False), "Sri Lanka")[0] is False
    assert rule_eligibility(job(location="Colombo, Sri Lanka"), "Sri Lanka")[0] is True
    assert rule_eligibility(job(description="We hire worldwide."), "Sri Lanka")[0] is True
    assert rule_eligibility(job(), "Sri Lanka")[0] is None


def test_grounding_flags_invented_numbers_and_skills():
    sources = "Python developer with FastAPI experience. 3 years of experience."
    ok = check_grounding(["I have 3 years with Python and FastAPI."], sources)
    assert ok == []
    bad = check_grounding(["I led a team of 12 and run Kubernetes clusters."], sources)
    assert any("12" in w for w in bad)
    assert any("kubernetes" in w.lower() for w in bad)


def test_match_explanation_is_deterministic():
    from app.core.config import get_settings
    from app.services.matching import explain

    class NeverCallLLM:
        def chat_json(self, *args, **kwargs):
            raise AssertionError("Matching explanation must not call Ollama")

    settings = get_settings()
    sample_job = SimpleNamespace(title="Backend Engineer", company="Acme")
    result = {
        "score": 0,
        "breakdown": {
            "skills": 80,
            "title": 90,
            "experience": 70,
            "qualifications": 100,
        },
        "matched_skills": ["Python", "FastAPI"],
        "skill_gaps": {
            "required": ["Docker"],
            "preferred": ["Kubernetes"],
        },
    }

    result["score"] = settings.prepare_threshold
    explanation = explain(NeverCallLLM(), sample_job, result)
    assert "Suggested action: apply" in explanation
    assert "Python" in explanation
    assert "Docker" in explanation

    result["score"] = settings.match_threshold
    assert "Suggested action: consider" in explain(NeverCallLLM(), sample_job, result)

    result["score"] = max(0, settings.match_threshold - 1)
    assert "Suggested action: skip" in explain(NeverCallLLM(), sample_job, result)



def test_ordinary_preparation_does_not_call_llm():
    from app.services.preparation import _generate

    class NeverCallLLM:
        def chat_json(self, *args, **kwargs):
            raise AssertionError("Ordinary preparation must not call Ollama")

    profile = SimpleNamespace(
        full_name="Test User",
        summary="Backend developer building Python APIs.",
        skills=["Python", "FastAPI", "Photoshop"],
        qualifications=["BSc Computer Science"],
        verified_facts=[],
    )
    job = SimpleNamespace(
        title="Junior Backend Developer",
        company="Acme",
        description="Build Python and FastAPI services.",
        requirements={"required_skills": ["Python", "FastAPI"]},
    )

    result = _generate(NeverCallLLM(), profile, None, job, [])

    assert "Test User" in result["cover_letter"]
    assert "Python" in result["cover_letter"]
    assert "FastAPI" in result["cover_letter"]
    assert "Photoshop" not in result["cover_letter"]
    assert result["email_subject"] == "Application for Junior Backend Developer"
    assert "attached" not in result["email_body"].lower()
    assert len(result["email_body"].split()) < 120
    assert result["answers"] == []


def test_ordinary_preparation_mentions_cv_only_when_selected():
    from app.services.preparation import _generate

    class NeverCallLLM:
        def chat_json(self, *args, **kwargs):
            raise AssertionError("Ordinary preparation must not call Ollama")

    profile = SimpleNamespace(
        full_name="Test User",
        summary="Backend developer.",
        skills=["Python"],
        qualifications=[],
        verified_facts=[],
    )
    job = SimpleNamespace(
        title="Backend Engineer",
        company="Acme",
        description="Python services.",
        requirements={},
    )
    cv = SimpleNamespace(text_content="Python backend developer")

    result = _generate(NeverCallLLM(), profile, cv, job, [])

    assert "CV attached" in result["email_body"]
    assert "attached" in result["email_body"].lower()
