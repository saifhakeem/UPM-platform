"""Lightweight, offline "AI" assistant for complaints.

It suggests a category, a priority, a one-line summary and flags likely
duplicates, for posts in English and Malay. The category comes from a small
trained classifier (classifier.py). The priority, the summary, and the duplicate
check use simple rules. Nothing depends on internet or an API key, and admins
can always override the result.
"""
import re
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from .classifier import predict_category
from .models import Area, Category, Complaint

SAME_AREA_BOOST = 1.6  # two posts about one place need fewer words in common

URGENT_WORDS = [
    "fire", "injur", "danger", "emergency", "flood", "accident", "electric shock",
    "gas leak", "collapse", "urgent", "unsafe", "attack", "assault",
    # Malay
    "kebakaran", "cedera", "bahaya", "kecemasan", "banjir", "kemalangan", "renjatan",
    "kebocoran gas", "runtuh", "segera", "tidak selamat", "serang",
]
HIGH_WORDS = [
    "broken", "leak", "blocked", "overflow", "no water", "power outage", "blackout",
    "harass", "theft", "stolen", "not working", "bite", "snake",
    # Malay
    "rosak", "bocor", "tersumbat", "melimpah", "tiada air", "tiada elektrik",
    "ganggu", "curi", "tidak berfungsi", "gigit", "ular",
]
LOW_WORDS = ["suggest", "suggestion", "idea", "would like", "improve", "request", "nice to have",
             "cadang", "tambah baik", "mohon"]

STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "have", "from", "are", "was", "were",
    "not", "but", "has", "had", "been", "very", "there", "their", "which", "when",
    "please", "near", "around", "since", "again", "still", "very", "also", "can",
}


def _text(title, description):
    return f"{title} {description}".lower()


def _tokens(text):
    return {w for w in re.findall(r"[a-z]{4,}", text.lower()) if w not in STOPWORDS}


def suggest_category(text, categories=None):
    categories = list(categories if categories is not None else Category.objects.all())
    name, _ = predict_category(text, categories)
    return next((c for c in categories if c.name == name), None)


def suggest_category_by_keywords(text, categories):
    """The first version of the helper. Kept so evaluate_ai can compare both."""
    best, best_score = None, 0
    for cat in categories:
        score = sum(text.count(k) for k in cat.keyword_list)
        if score > best_score:
            best, best_score = cat, score
    return best


def suggest_priority(text):
    if any(w in text for w in URGENT_WORDS):
        return Complaint.Priority.URGENT
    if any(w in text for w in HIGH_WORDS):
        return Complaint.Priority.HIGH
    if any(w in text for w in LOW_WORDS):
        return Complaint.Priority.LOW
    return Complaint.Priority.MEDIUM


def summarise(description, limit=140):
    first = re.split(r"(?<=[.!?])\s+", description.strip())[0]
    first = " ".join(first.split())
    return first if len(first) <= limit else first[: limit - 1].rstrip() + "…"


def find_duplicate(
    title, description, category=None, exclude_pk=None, threshold=0.5, area=None
):
    """Find the most similar open post. The same area needs fewer words in common."""
    tokens = _tokens(f"{title} {description}")
    if len(tokens) < 3:
        return None
    since = timezone.now() - timedelta(days=60)
    qs = Complaint.objects.filter(created_at__gte=since).exclude(
        status__in=[Complaint.Status.RESOLVED, Complaint.Status.REJECTED]
    )
    if category is not None:
        qs = qs.filter(category=category)
    if exclude_pk:
        qs = qs.exclude(pk=exclude_pk)
    if area is not None and area.name == Area.OTHER:
        area = None  # "Other" says nothing about the place
    if area is not None:
        # A broken light in the library is not the same problem as one in the college.
        qs = qs.filter(Q(area=area) | Q(area=None) | Q(area__name=Area.OTHER))
    best, best_score = None, 0.0
    for other in qs[:200]:
        other_tokens = _tokens(f"{other.title} {other.description}")
        if not other_tokens:
            continue
        score = len(tokens & other_tokens) / len(tokens | other_tokens)
        if area is not None and other.area_id == area.pk:
            score *= SAME_AREA_BOOST
        if score > best_score:
            best, best_score = other, score
    return best if best_score >= threshold else None


def analyse(title, description, exclude_pk=None, area=None):
    text = _text(title, description)
    category = suggest_category(text)
    return {
        "category": category,
        "priority": suggest_priority(text),
        "summary": summarise(description or title),
        "duplicate": find_duplicate(title, description, category, exclude_pk, area=area),
    }
