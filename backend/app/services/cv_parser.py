# \backend\app\services\cv_parser.py

# backend/app/services/cv_parser.py
"""Read-only CV handling: text extraction + skill detection. CVs are never rewritten."""
import re
from pathlib import Path

from docx import Document
from pypdf import PdfReader

from app.services.ollama import OllamaClient, OllamaError
from app.services.text_utils import normalize_skills, skill_in_text

KNOWN_SKILLS = [
    "python", "java", "javascript", "typescript", "c#", "c++", "golang", "rust", "php", "ruby", "kotlin",
    "swift", "sql", "react", "angular", "vue", "next.js", "node.js", "django", "flask", "fastapi",
    "spring boot", ".net", "laravel", "html", "css", "tailwind", "postgresql", "mysql", "mongodb", "redis",
    "elasticsearch", "docker", "kubernetes", "terraform", "ansible", "aws", "azure", "gcp", "linux", "git",
    "ci/cd", "jenkins", "github actions", "rest api", "graphql", "microservices", "kafka", "rabbitmq",
    "machine learning", "deep learning", "natural language processing", "pytorch", "tensorflow", "pandas",
    "numpy", "scikit-learn", "power bi", "tableau", "excel", "figma", "scrum", "agile", "jira", "selenium",
    "pytest", "n8n", "ollama", "data analysis", "devops", "react native", "flutter",
]


def extract_text(path: Path, ext: str) -> str:
    if ext == ".pdf":
        reader = PdfReader(str(path))
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
    elif ext == ".docx":
        doc = Document(str(path))
        parts = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                parts.append(" | ".join(c.text for c in row.cells))
        text = "\n".join(parts)
    else:
        raise ValueError(f"Unsupported file type: {ext}")
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def keyword_skills(text: str) -> list[str]:
    low = text.lower()
    return [s for s in KNOWN_SKILLS if skill_in_text(s, low)]


SKILLS_SCHEMA = {"type": "object", "properties": {"skills": {"type": "array", "items": {"type": "string"}}}, "required": ["skills"]}
SKILLS_SYSTEM = (
    "You are a CV skill extractor. List the technical skills, tools, languages, frameworks and certifications "
    "that are EXPLICITLY written in the CV. Do not infer or add anything that is not written. Return JSON only."
)


def extract_skills(text: str, llm: OllamaClient | None) -> list[str]:
    found = keyword_skills(text)
    if llm is not None:
        try:
            data = llm.chat_json(SKILLS_SYSTEM, text[:7000], schema=SKILLS_SCHEMA)
            low = text.lower()
            # keep only skills that literally appear in the CV (guards against hallucination)
            found += [s for s in normalize_skills(data.get("skills")) if skill_in_text(s, low)]
        except (OllamaError, ValueError):
            pass
    return normalize_skills(found)[:60]
