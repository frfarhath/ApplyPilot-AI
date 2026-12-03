# \backend\tests\conftest.py

# backend/tests/conftest.py
import hashlib
import os
import tempfile

# Must be set before the app is imported.
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["CV_STORAGE_DIR"] = tempfile.mkdtemp(prefix="applypilot-cvs-")
os.environ["API_KEY"] = ""
os.environ["SMTP_HOST"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.services.ollama import get_ollama  # noqa: E402


class FakeLLM:
    """Deterministic stand-in for Ollama so tests never need a model."""

    model = "fake"

    def chat_json(self, system, user, schema=None):
        s = system.lower()
        if "job requirements extractor" in s:
            return {
                "required_skills": ["Python", "FastAPI", "PostgreSQL", "Docker"],
                "preferred_skills": ["Kubernetes"],
                "min_years_experience": 2,
                "qualifications": ["Bachelor's degree in computer science"],
                "seniority": "mid", "remote_policy": "remote", "location_constraints": "",
                "work_authorization_required": False, "responsibilities_summary": "Build backend APIs.",
            }
        if "eligibility analyst" in s:
            return {"eligible": True, "confidence": 0.9, "reason": "No restriction found"}
        if "match explainer" in s:
            return {"explanation": "Strong skills overlap.", "recommendation": "apply"}
        if "cv skill extractor" in s:
            return {"skills": ["Python", "FastAPI"]}
        if "application writer" in s:
            return {
                "cover_letter": "Dear Hiring Team, I build Python and FastAPI services. Regards, Test User",
                "email_subject": "Application: Backend Engineer",
                "email_body": "Hello, please find my CV attached. Test User",
                "answers": [],
            }
        raise AssertionError(f"Unexpected prompt: {system[:60]}")

    def embed(self, text):
        vec = [0.0] * 16
        for tok in text.lower().split():
            vec[int(hashlib.md5(tok.encode()).hexdigest(), 16) % 16] += 1.0
        return vec

    def health(self):
        return {"ok": True}


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


@pytest.fixture
def llm():
    return FakeLLM()


@pytest.fixture
def client(llm):
    app.dependency_overrides[get_ollama] = lambda: llm
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
