"""Knowledge base loading and keyword retrieval for chat and form options."""

from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Any

_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does",
    "for", "from", "how", "i", "in", "is", "it", "me", "my", "of", "on",
    "or", "please", "tell", "that", "the", "this", "to", "what", "when",
    "where", "which", "who", "will", "with", "you", "your",
}

_SYNONYMS: dict[str, set[str]] = {
    "fee": {"fees", "cost", "price", "pricing", "tuition", "emi", "installment", "inr"},
    "fees": {"fee", "cost", "price", "pricing", "tuition", "emi", "installment", "inr"},
    "cost": {"fee", "fees", "price", "pricing", "emi"},
    "price": {"fee", "fees", "cost", "pricing", "emi"},
    "duration": {"long", "weeks", "months", "schedule", "timing", "batch"},
    "syllabus": {"curriculum", "topics", "learn", "cover", "modules"},
    "enroll": {"enrol", "join", "apply", "admission", "register", "signup", "callback"},
    "contact": {"email", "phone", "call", "address", "location", "hours", "support"},
    "certificate": {"certification", "placement", "job", "career", "interview"},
    "refund": {"cancel", "cancellation", "transfer"},
    "automation": {"workflow", "workflows", "process"},
    "ai": {"llm", "genai", "generative", "rag", "agents"},
}


@dataclass(frozen=True)
class KnowledgeEntry:
    """A searchable unit extracted from knowledge_base.json."""

    category: str
    title: str
    content: str
    keywords: frozenset[str]


def _tokenize(text: str) -> set[str]:
    """Extract normalized alphanumeric tokens, excluding common stop words."""
    tokens = set(re.findall(r"[a-z0-9]+", text.lower()))
    return {t for t in tokens if len(t) > 1 and t not in _STOP_WORDS}


def _expand_tokens(tokens: set[str]) -> set[str]:
    """Expand query tokens with lightweight domain synonyms for better recall."""
    expanded = set(tokens)
    for token in tokens:
        expanded.update(_SYNONYMS.get(token, set()))
    return expanded


def load_knowledge_base(path: Path) -> dict[str, Any]:
    """Load the JSON knowledge base file from disk."""
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def get_course_names(kb_data: dict[str, Any]) -> list[str]:
    """Return ordered course names for populating the lead capture dropdown."""
    courses = kb_data.get("courses", [])
    return [str(course["name"]) for course in courses if course.get("name")]


def build_entries(kb_data: dict[str, Any]) -> list[KnowledgeEntry]:
    """Flatten courses, FAQs, and contact details into searchable entries."""
    entries: list[KnowledgeEntry] = []

    for course in kb_data.get("courses", []):
        syllabus_lines = "\n".join(f"- {item}" for item in course.get("syllabus", []))
        content = (
            f"Course: {course['name']}\n"
            f"Duration: {course['duration']}\n"
            f"Fee: {course['fee_inr']}\n"
            f"Eligibility: {course['eligibility']}\n"
            f"Syllabus:\n{syllabus_lines}"
        )
        entries.append(
            KnowledgeEntry(
                category="course",
                title=course["name"],
                content=content,
                keywords=frozenset(_tokenize(content)),
            )
        )

    for faq in kb_data.get("faqs", []):
        content = f"FAQ: {faq['question']}\nAnswer: {faq['answer']}"
        entries.append(
            KnowledgeEntry(
                category="faq",
                title=faq["question"],
                content=content,
                keywords=frozenset(_tokenize(content)),
            )
        )

    contact = kb_data.get("contact", {})
    if contact:
        content = (
            f"Contact Email: {contact.get('email', '')}\n"
            f"Phone: {contact.get('phone', '')}\n"
            f"Hours: {contact.get('hours', '')}\n"
            f"Location: {contact.get('location', '')}"
        )
        entries.append(
            KnowledgeEntry(
                category="contact",
                title="Admissions Contact Information",
                content=content,
                keywords=frozenset(_tokenize(content + " contact reach support")),
            )
        )

    return entries


def retrieve_relevant_entries(
    query: str,
    kb_data: dict[str, Any],
    top_k: int = 4,
) -> list[tuple[KnowledgeEntry, int]]:
    """Return the top-k knowledge base entries ranked by keyword overlap score."""
    entries = build_entries(kb_data)
    raw_tokens = _tokenize(query)
    expanded_tokens = _expand_tokens(raw_tokens)

    scored: list[tuple[KnowledgeEntry, int]] = []
    for entry in entries:
        exact_hits = len(raw_tokens & entry.keywords)
        synonym_hits = len(expanded_tokens & entry.keywords)
        title_hits = len(expanded_tokens & _tokenize(entry.title))
        # Weight exact matches and title matches higher so specific course asks win.
        score = (exact_hits * 3) + synonym_hits + (title_hits * 2)
        if score > 0:
            scored.append((entry, score))

    scored.sort(key=lambda item: item[1], reverse=True)
    return scored[:top_k]


def format_context_for_prompt(query: str, kb_data: dict[str, Any], top_k: int = 4) -> str:
    """Format top matching entries into a context block for the LLM prompt."""
    matches = retrieve_relevant_entries(query, kb_data, top_k=top_k)
    if not matches:
        # Provide course names and contact summary so the model never hallucinates offerings.
        course_list = ", ".join(get_course_names(kb_data))
        contact = kb_data.get("contact", {})
        return (
            f"Available Courses: {course_list}\n"
            f"Admissions Contact: {contact.get('email', '')} | {contact.get('phone', '')}"
        )

    return "\n\n---\n\n".join(entry.content for entry, _ in matches)


def build_fallback_reply(query: str, kb_data: dict[str, Any], business_name: str) -> str:
    """Generate a deterministic answer from the knowledge base when Gemini is unavailable."""
    matches = retrieve_relevant_entries(query, kb_data, top_k=3)
    if not matches:
        course_names = ", ".join(get_course_names(kb_data))
        return (
            f"Thanks for contacting {business_name}. I do not have a specific match for "
            f"that question in our knowledge base.\n\n"
            f"Our current programs are: {course_names}.\n"
            "Please share your details in the inquiry form on this page and our "
            "admissions team will help you directly."
        )

    sections = [entry.content for entry, _ in matches]
    joined = "\n\n".join(sections)
    return (
        f"Here is what I found from {business_name}'s program guide:\n\n"
        f"{joined}\n\n"
        "If you would like to enroll or speak with an advisor, please fill out the "
        "lead inquiry form on this page."
    )
