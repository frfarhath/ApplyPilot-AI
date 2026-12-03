# \backend\tests\test_api_flow.py

# backend/tests/test_api_flow.py
import io

from docx import Document

PROFILE = {
    "full_name": "Test User", "email": "test@example.com", "location": "Colombo, Sri Lanka",
    "summary": "Backend developer building APIs.", "skills": ["Python", "FastAPI", "PostgreSQL", "Docker"],
    "qualifications": ["BSc Computer Science"], "experience_years": 3,
    "target_titles": ["Backend Engineer"], "target_skills": ["Python", "FastAPI"],
}

CV_TEXT = (
    "Test User - Backend Developer. Built REST APIs with Python and FastAPI, deployed with Docker, "
    "stored data in PostgreSQL. Three years of professional experience delivering production services, "
    "writing tests with pytest and automating pipelines. BSc in Computer Science."
)


def make_docx(text: str) -> bytes:
    doc = Document()
    doc.add_paragraph(text)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def upload_cv(client, label="Backend CV", text=CV_TEXT):
    return client.post(
        "/api/v1/cvs", data={"label": label},
        files={"file": ("cv.docx", make_docx(text), "application/octet-stream")},
    )


JOB = {
    "title": "Senior Backend Engineer", "company": "Acme", "location": "Remote - Worldwide", "remote": True,
    "description": "Build APIs with Python, FastAPI, PostgreSQL and Docker. Remote worldwide. 2+ years experience.",
    "url": "https://acme.example/jobs/1", "apply_url": "https://acme.example/jobs/1/apply",
}


def test_health(client):
    assert client.get("/health").json()["database"] is True


def test_cv_upload_validation(client):
    r = client.post("/api/v1/cvs", data={"label": "x"}, files={"file": ("cv.txt", b"hello", "text/plain")})
    assert r.status_code == 415
    r = client.post("/api/v1/cvs", data={"label": "x"}, files={"file": ("cv.pdf", b"not a pdf", "application/pdf")})
    assert r.status_code == 415
    ok = upload_cv(client)
    assert ok.status_code == 201 and "python" in ok.json()["skills"]
    cv_id = ok.json()["id"]
    assert client.get(f"/api/v1/cvs/{cv_id}/text").text.startswith("Test User")
    assert client.get(f"/api/v1/cvs/{cv_id}/file").status_code == 200


def test_full_flow_never_submits_without_approval(client):
    assert client.put("/api/v1/profile", json=PROFILE).status_code == 200
    cv1 = upload_cv(client, "Backend CV").json()["id"]
    upload_cv(client, "Design CV", "Graphic designer using Figma and Photoshop for branding projects. " * 6)

    r = client.post("/api/v1/jobs/manual", json=JOB)
    assert r.status_code == 201
    job = r.json()
    assert job["status"] == "matched"
    assert job["match_score"] >= 60
    assert job["selected_cv_id"] == cv1  # backend CV beats the design CV
    assert job["eligibility"]["status"] == "eligible"

    # prepare -> draft; apply link blocked until approved
    app = client.post("/api/v1/applications/prepare", json={"job_id": job["id"]}).json()
    assert app["review_status"] == "draft" and app["cv_id"] == cv1
    assert client.get(f"/api/v1/applications/{app['id']}/apply-link").status_code == 409
    assert client.post(f"/api/v1/applications/{app['id']}/mark-submitted").status_code == 409

    # edit resets review, then approve
    edited = client.patch(f"/api/v1/applications/{app['id']}/materials", json={"email_body": "Hi, CV attached."})
    assert edited.json()["review_status"] == "draft"
    approved = client.post(f"/api/v1/applications/{app['id']}/approve", json={"acknowledge_warnings": True})
    assert approved.status_code == 200 and approved.json()["review_status"] == "approved"

    link = client.get(f"/api/v1/applications/{app['id']}/apply-link").json()
    assert link["apply_url"] == "https://acme.example/jobs/1/apply"

    # user confirms manual submission, then tracks the outcome
    sub = client.post(f"/api/v1/applications/{app['id']}/mark-submitted").json()
    assert sub["status"] == "submitted" and sub["follow_up_at"]
    assert client.patch(f"/api/v1/applications/{app['id']}/materials", json={"email_body": "x"}).status_code == 409
    iv = client.patch(f"/api/v1/applications/{app['id']}/status", json={"status": "interview"})
    assert iv.json()["status"] == "interview"

    dash = client.get("/api/v1/dashboard").json()
    assert dash["applications_by_status"]["interview"] == 1
    assert client.get("/api/v1/notifications").json()[0]["kind"] == "application_update"


def test_us_only_job_is_filtered_out(client):
    client.put("/api/v1/profile", json=PROFILE)
    job = client.post("/api/v1/jobs/manual", json={
        **JOB, "url": "https://acme.example/jobs/2",
        "description": "Build APIs with Python and FastAPI. This role is US only. 2+ years experience.",
    }).json()
    assert job["status"] == "filtered_out"
    assert "eligibility" in job["filter_reason"]


def test_duplicates_are_detected(client):
    client.put("/api/v1/profile", json=PROFILE)
    item = {"source": "himalayas", "external_id": "a", "title": "Backend Engineer", "company": "Acme Inc",
            "description": JOB["description"], "remote": True, "url": "https://x.example/a"}
    dup = {**item, "source": "rss", "external_id": "b", "url": "https://y.example/b", "company": "ACME"}
    assert client.post("/api/v1/jobs/ingest", json={"jobs": [item, dup]}).json()["created"] == 2
    stats = client.post("/api/v1/pipeline/process").json()
    assert stats["processed"] == 1 and stats["duplicates"] == 1
    assert client.post("/api/v1/pipeline/match").json()["matched"] == 1


def test_preparation_requires_profile(client):
    client.put("/api/v1/profile", json={"location": "Sri Lanka"})
    upload_cv(client)
    job = client.post("/api/v1/jobs/manual", json=JOB).json()
    assert job["status"] == "matched"
    r = client.post("/api/v1/applications/prepare", json={"job_id": job["id"]})
    assert r.status_code == 422



def test_wf05_notifies_prepared_applications_once(client):
    assert client.put("/api/v1/profile", json=PROFILE).status_code == 200
    assert upload_cv(client).status_code == 201

    job_response = client.post("/api/v1/jobs/manual", json=JOB)
    assert job_response.status_code == 201

    app_response = client.post(
        "/api/v1/applications/prepare",
        json={"job_id": job_response.json()["id"]},
    )
    assert app_response.status_code == 201
    application = app_response.json()
    assert application["status"] == "prepared"
    assert application["review_status"] == "draft"

    first = client.post("/api/v1/pipeline/notify")
    assert first.status_code == 200
    assert first.json()["prepared_application_notifications"] == 1

    second = client.post("/api/v1/pipeline/notify")
    assert second.status_code == 200
    assert second.json()["prepared_application_notifications"] == 0

    # WF-05 must not approve or submit the application.
    current = client.get(
        f"/api/v1/applications/{application['id']}"
    ).json()
    assert current["status"] == "prepared"
    assert current["review_status"] == "draft"
    assert current["approved_at"] is None
    assert current["submitted_at"] is None


def _pdf_cv(client, tmp_path):
    from app.core.database import SessionLocal
    from app.models import Cv
    cv_id = upload_cv(client).json()["id"]
    pdf = tmp_path / "cv.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%test\n")
    with SessionLocal() as db:
        cv = db.get(Cv, cv_id)
        cv.stored_path, cv.filename, cv.content_type = str(pdf), "Test_User_CV.pdf", "application/pdf"
        db.commit()


def _prepared_app(client, tmp_path, monkeypatch):
    from app.core.config import get_settings
    s = get_settings()
    monkeypatch.setattr(s, "employer_email_enabled", True)
    monkeypatch.setattr(s, "smtp_host", "smtp.test")
    client.put("/api/v1/profile", json=PROFILE)
    _pdf_cv(client, tmp_path)
    job = client.post("/api/v1/jobs/manual", json=JOB).json()
    return client.post("/api/v1/applications/prepare", json={"job_id": job["id"]}).json()


def test_employer_email_sent_once_with_approved_content(client, tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr("app.services.employer_email._smtp_send", lambda m: sent.append(m))
    app = _prepared_app(client, tmp_path, monkeypatch)
    base = f"/api/v1/applications/{app['id']}"

    # no confirmed recipient -> refused, and NOT approved
    r = client.post(f"{base}/approve", json={"acknowledge_warnings": True, "send_email": True})
    assert r.status_code == 409 and not sent
    assert client.get(base).json()["review_status"] == "draft"

    client.patch(f"{base}/recipient", json={"recipient_email": "hr@acme.example"})
    done = client.post(f"{base}/approve", json={"acknowledge_warnings": True, "send_email": True}).json()
    assert done["email_status"] == "sent" and done["status"] == "prepared" and not done["submitted_at"]
    msg = sent[0]
    assert msg["To"] == "hr@acme.example" and msg["Subject"] == app["email_subject"]
    assert msg.get_body().get_content().strip() == app["email_body"].strip()
    assert [p.get_content_type() for p in msg.iter_attachments()] == ["application/pdf"]

    assert client.post(f"{base}/send-email").status_code == 409       # never twice
    assert len(sent) == 1
    assert client.patch(f"{base}/materials", json={"email_body": "x"}).status_code == 409  # locked


def test_employer_email_failure_is_recorded_and_retryable(client, tmp_path, monkeypatch):
    calls = {"n": 0}
    def flaky(_msg):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("smtp down")
    monkeypatch.setattr("app.services.employer_email._smtp_send", flaky)
    app = _prepared_app(client, tmp_path, monkeypatch)
    base = f"/api/v1/applications/{app['id']}"
    client.patch(f"{base}/recipient", json={"recipient_email": "hr@acme.example"})
    first = client.post(f"{base}/approve", json={"acknowledge_warnings": True, "send_email": True}).json()
    assert first["review_status"] == "approved" and first["email_status"] == "failed"
    retry = client.post(f"{base}/send-email").json()
    assert retry["email_status"] == "sent" and retry["email_attempts"] == 2


def test_docx_cv_is_not_emailed(client, tmp_path, monkeypatch):
    from app.core.config import get_settings
    s = get_settings()
    monkeypatch.setattr(s, "employer_email_enabled", True)
    monkeypatch.setattr(s, "smtp_host", "smtp.test")
    client.put("/api/v1/profile", json=PROFILE)
    upload_cv(client)  # DOCX
    job = client.post("/api/v1/jobs/manual", json=JOB).json()
    app = client.post("/api/v1/applications/prepare", json={"job_id": job["id"]}).json()
    base = f"/api/v1/applications/{app['id']}"
    client.patch(f"{base}/recipient", json={"recipient_email": "hr@acme.example"})
    r = client.post(f"{base}/approve", json={"acknowledge_warnings": True, "send_email": True})
    assert r.status_code == 409 and "PDF" in r.json()["detail"]