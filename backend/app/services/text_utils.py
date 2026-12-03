# \backend\app\services\text_utils.py

# backend/app/services/text_utils.py
import hashlib
import html as htmllib
import re
from urllib.parse import parse_qsl, urlencode, urlsplit

from bs4 import BeautifulSoup

# canonical skill -> aliases
SKILL_ALIASES: dict[str, list[str]] = {
    "javascript": ["js", "ecmascript"],
    "typescript": ["ts"],
    "python": ["python3"],
    "postgresql": ["postgres", "psql"],
    "kubernetes": ["k8s"],
    "react": ["reactjs", "react.js"],
    "node.js": ["nodejs", "node js", "node"],
    "vue": ["vuejs", "vue.js"],
    "next.js": ["nextjs"],
    "aws": ["amazon web services"],
    "gcp": ["google cloud", "google cloud platform"],
    "machine learning": ["ml"],
    "natural language processing": ["nlp"],
    "ci/cd": ["cicd", "ci cd", "continuous integration"],
    "c#": ["csharp", "c sharp"],
    ".net": ["dotnet", "dot net"],
    "golang": ["go lang"],
    "fastapi": ["fast api"],
    "rest api": ["rest apis", "restful api", "restful apis", "rest"],
    "sql": ["structured query language"],
}
_ALIAS_TO_CANON = {a: c for c, al in SKILL_ALIASES.items() for a in al}


def normalize_skill(skill: str) -> str:
    s = re.sub(r"\s+", " ", skill.lower().strip()).strip(" .,;:()[]")
    return _ALIAS_TO_CANON.get(s, s)


def normalize_skills(skills) -> list[str]:
    seen, out = set(), []
    for s in skills or []:
        if not isinstance(s, str):
            continue
        n = normalize_skill(s)
        if n and n not in seen:
            seen.add(n)
            out.append(n)
    return out


def skill_in_text(skill: str, text_lower: str) -> bool:
    """Whole-word match of a skill (or any alias) in already-lowercased text."""
    canon = normalize_skill(skill)
    for term in [canon, *SKILL_ALIASES.get(canon, [])]:
        if re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text_lower):
            return True
    return False


def html_to_text(raw: str) -> str:
    if not raw:
        return ""
    if "&lt;" in raw and "<" not in raw:  # e.g. Greenhouse returns escaped HTML
        raw = htmllib.unescape(raw)
    if re.search(r"</?[a-zA-Z][^>]*>", raw):
        raw = BeautifulSoup(raw, "html.parser").get_text("\n")
    raw = htmllib.unescape(raw)
    raw = re.sub(r"[ \t\r\f\v]+", " ", raw)
    raw = re.sub(r"\n\s*\n+", "\n\n", raw)
    return raw.strip()


_KEEP_QUERY = {"gh_jid", "id", "jobid", "job_id", "jid", "jk", "currentjobid"}


def canonical_url(url: str | None) -> str | None:
    if not url:
        return None
    parts = urlsplit(url.strip())
    if not parts.netloc:
        return None
    host = parts.netloc.lower().removeprefix("www.")
    query = urlencode(sorted((k, v) for k, v in parse_qsl(parts.query) if k.lower() in _KEEP_QUERY))
    path = parts.path.rstrip("/")
    return f"{host}{path}" + (f"?{query}" if query else "")


_COMPANY_SUFFIX = re.compile(r"\b(inc|ltd|llc|pvt|private|limited|corp|corporation|gmbh|co|plc)\b")


def _key(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def dedupe_key(title: str, company: str) -> str | None:
    comp = re.sub(r"\s+", " ", _COMPANY_SUFFIX.sub("", _key(company))).strip()
    if not comp:
        return None  # without a company a title-only key would create false duplicates
    return hashlib.sha1(f"{comp}|{_key(title)}".encode()).hexdigest()


def extract_years(text: str) -> float | None:
    """Heuristic fallback for 'N+ years of experience'."""
    vals = []
    for m in re.finditer(r"(\d{1,2})\s*\+?\s*(?:years?|yrs?)\b", text.lower()):
        window = text.lower()[m.end(): m.end() + 60]
        if "experience" in window or "experience" in text.lower()[max(0, m.start() - 40): m.start()]:
            vals.append(float(m.group(1)))
    return min(max(vals), 20.0) if vals else None


def tokens(s: str) -> list[str]:
    return re.findall(r"[a-z0-9+#.]+", s.lower())
