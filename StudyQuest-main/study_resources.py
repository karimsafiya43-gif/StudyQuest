"""Trusted video resources for StudyQuest topics.

Design note: this module never stores or invents individual video URLs, which
go stale or can be wrong. Instead it keeps a short, hand-curated list of
reputable educational channels for each subject and builds YouTube *search*
links scoped to a topic (and optionally to one channel). The student always
lands on real, current results from a channel they can recognise.

To add a channel, append a ``(channel name, what it is good for)`` tuple to
the right subject below. Use the channel's exact public name so the search
finds it.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote_plus

YOUTUBE_SEARCH_URL = "https://www.youtube.com/results?search_query="

# Channels that work for almost any subject.
GENERAL_CHANNELS: tuple[tuple[str, str], ...] = (
    ("Khan Academy", "Step-by-step lessons from school level to early university"),
    ("CrashCourse", "Fast, well-structured overviews of whole chapters"),
    ("TED-Ed", "Short animated explainers that build intuition"),
)

# Keys must match study_engine.SUBJECT_CATEGORIES.
SUBJECT_CHANNELS: dict[str, tuple[tuple[str, str], ...]] = {
    "Mathematics": (
        ("Khan Academy", "Full lessons plus practice, beginner to calculus"),
        ("3Blue1Brown", "Visual intuition for why the maths works"),
        ("The Organic Chemistry Tutor", "Long, worked-example problem walkthroughs"),
        ("Professor Leonard", "Full-length college lectures, very thorough"),
    ),
    "Physics": (
        ("Khan Academy", "Clear derivations and worked problems"),
        ("The Organic Chemistry Tutor", "Lots of solved physics problems"),
        ("minutephysics", "Short, sharp explanations of big ideas"),
        ("Veritasium", "Concept-first science storytelling"),
    ),
    "Chemistry": (
        ("Khan Academy", "Core chemistry lessons with examples"),
        ("The Organic Chemistry Tutor", "Calculation-heavy problem practice"),
        ("CrashCourse", "Chapter-by-chapter chemistry overview"),
        ("Professor Dave Explains", "Clear walkthroughs of fundamentals"),
    ),
    "Biology": (
        ("Khan Academy", "Detailed biology lessons"),
        ("Amoeba Sisters", "Friendly, illustrated school biology"),
        ("CrashCourse", "Quick big-picture biology review"),
        ("Ninja Nerd", "In-depth lecture-style explanations"),
    ),
    "General Science": (
        ("Khan Academy", "Science lessons across disciplines"),
        ("CrashCourse", "Broad science overviews"),
        ("Veritasium", "Concept-first science explainers"),
        ("TED-Ed", "Short animated science explainers"),
    ),
    "Computer Science": (
        ("CS50", "Harvard's introductory computer science course"),
        ("freeCodeCamp.org", "Long, free, project-based courses"),
        ("Computerphile", "How computing ideas work, explained by academics"),
        ("Khan Academy", "Computing and algorithms basics"),
    ),
    "Economics": (
        ("Khan Academy", "Micro and macroeconomics lessons"),
        ("CrashCourse", "Economics chapter overviews"),
        ("Marginal Revolution University", "University-level economics courses"),
    ),
    "History": (
        ("CrashCourse", "World and US history overviews"),
        ("Khan Academy", "History lessons with sources and context"),
        ("TED-Ed", "Short animated history stories"),
    ),
    "Geography": (
        ("CrashCourse", "Geography and human geography overviews"),
        ("Khan Academy", "Geography and world-systems lessons"),
        ("TED-Ed", "Short animated explainers"),
    ),
    "English & Literature": (
        ("CrashCourse", "Literature and writing overviews"),
        ("TED-Ed", "Short literature and language explainers"),
        ("Khan Academy", "Grammar and reading lessons"),
    ),
}


def youtube_search_url(query: str) -> str:
    """Return a YouTube search URL for ``query``."""
    return YOUTUBE_SEARCH_URL + quote_plus(query.strip())


def channels_for_subject(subject: str) -> tuple[tuple[str, str], ...]:
    """Trusted channels for a subject, falling back to general ones."""
    return SUBJECT_CHANNELS.get(subject, GENERAL_CHANNELS)


def build_video_suggestions(
    subject: str,
    topic_title: str,
    search_queries: list[str] | None = None,
    max_channels: int = 3,
) -> dict[str, Any]:
    """Build video links for a topic.

    Returns ``{"searches": [...], "channels": [...]}`` where each item has a
    ``label``, ``url`` and (for channels) a ``note``.

    * ``searches`` come from the AI-suggested search phrases for the topic,
      which are plain text queries (never URLs), so they cannot be broken or
      fabricated links.
    * ``channels`` are trusted channels for the subject, each searched for the
      topic title.
    """
    topic_title = (topic_title or "").strip()
    searches: list[dict[str, str]] = []
    seen: set[str] = set()
    for query in search_queries or []:
        if not isinstance(query, str):
            continue
        clean = " ".join(query.split())[:120]
        if clean and clean.casefold() not in seen:
            seen.add(clean.casefold())
            searches.append({"label": clean, "url": youtube_search_url(clean)})
    if not searches and topic_title:
        fallback = f"{topic_title} explained"
        searches.append({"label": fallback, "url": youtube_search_url(fallback)})

    channels: list[dict[str, str]] = []
    for name, note in channels_for_subject(subject)[:max_channels]:
        channels.append(
            {
                "label": name,
                "note": note,
                "url": youtube_search_url(f"{topic_title} {name}".strip()),
            }
        )
    return {"searches": searches, "channels": channels}
