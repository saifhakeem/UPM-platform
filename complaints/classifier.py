"""Small text classifier that learns complaint categories from example posts.

It combines two signals:
1. A multinomial Naive Bayes model, trained on example posts in English and
   Malay (ai_data/training_posts.csv) and on complaints an admin has reviewed.
2. The keywords of each category, with a direct Malay translation.

Everything is plain Python, so it needs no extra package, internet, or API key.
"""
import csv
import math
import re
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "ai_data"
SMOOTHING = 1.0
KEYWORD_WEIGHT = 4.0  # how much one keyword adds to a category's score
MAX_REVIEWED = 500

# Common words that say nothing about the category.
COMMON_WORDS = set(
    "the and for that this with have from are was were not but has had been very there their "
    "which when our its his her they you your she him who can cannot will near after every "
    "yang dan di ke dari ini itu saya kami kita untuk pada tidak ada sangat dengan telah akan "
    "sudah belum oleh juga dalam atau setiap selalu".split()
)

# Direct Malay translations of the English keywords in the Category table.
MALAY_KEYWORDS = {
    "Facilities & Maintenance": "rosak, pecah, bocor, lampu, penghawa dingin, tandas, pintu, tingkap, baiki, dibaiki, lif, kipas",
    "Safety & Security": "keselamatan, bahaya, curi, dicuri, gelap, pengawal, ganggu, mengganggu, kemalangan, kebakaran",
    "Cleanliness & Environment": "sampah, kotor, bau, berbau, longkang, banjir, perosak, lipas, nyamuk",
    "Transport & Parking": "letak kereta, bas, lalu lintas, jalan, lubang, berlubang, kenderaan, basikal",
    "IT & Internet": "rangkaian, laman web, log masuk, sistem, perlahan",
    "Community Suggestions": "cadang, cadangan, cadangkan, mencadangkan, acara, program, aktiviti, mohon",
}


def features(text):
    """Words plus short word starts, so 'flood' and 'flooded' count as similar."""
    words = [w for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in COMMON_WORDS]
    return words + [f"{w[:4]}*" for w in words if len(w) >= 4]


def count_keywords(text, words):
    """Count keywords in the text. A keyword must start at the start of a word."""
    text = text.lower()
    return sum(1 for w in words if re.search(rf"\b{re.escape(w)}", text))


class NaiveBayes:
    def __init__(self, examples, smoothing=SMOOTHING):
        self.smoothing = smoothing
        self.word_counts = defaultdict(Counter)
        self.labels = Counter()
        self.vocabulary = set()
        for label, text in examples:
            found = features(text)
            self.labels[label] += 1
            self.word_counts[label].update(found)
            self.vocabulary.update(found)
        self.totals = {label: sum(c.values()) for label, c in self.word_counts.items()}

    def predict(self, text, keywords=None):
        """Return (label, confidence), or (None, 0) when no word is known."""
        known = [f for f in features(text) if f in self.vocabulary]
        hits = {k: count_keywords(text, words) for k, words in (keywords or {}).items()}
        if not known and not any(hits.values()):
            return None, 0.0
        size, examples = len(self.vocabulary), sum(self.labels.values())
        # Only suggest categories that exist, including new ones that have keywords only.
        labels = set(self.labels) if keywords is None else set(keywords)
        labels = [k for k in sorted(labels) if self.labels[k] or hits.get(k)]
        if not labels:
            return None, 0.0
        scores = {}
        for label in labels:
            bottom = self.totals.get(label, 0) + self.smoothing * size
            scores[label] = math.log((self.labels[label] + 1) / (examples + len(labels))) + sum(
                math.log((self.word_counts[label][f] + self.smoothing) / bottom) for f in known
            )
            scores[label] += KEYWORD_WEIGHT * hits.get(label, 0)
        best = max(scores, key=scores.get)
        confidence = 1 / sum(math.exp(s - scores[best]) for s in scores.values())
        return best, confidence


def read_posts(name):
    with open(DATA_DIR / name, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


@lru_cache(maxsize=1)
def training_examples():
    return tuple((row["category"], row["text"]) for row in read_posts("training_posts.csv"))


def reviewed_examples():
    """Complaints whose category an admin has confirmed or changed."""
    from .models import Complaint

    rows = (
        Complaint.objects.filter(responses__isnull=False)
        .exclude(category__name="Other")
        .distinct()
        .order_by("-created_at")
        .values_list("category__name", "title", "description")[:MAX_REVIEWED]
    )
    return tuple((name, f"{title} {description}") for name, title, description in rows)


@lru_cache(maxsize=4)
def _model(reviewed):
    return NaiveBayes(training_examples() + reviewed)


def category_keywords(categories):
    """English keywords from the database plus their Malay translations."""
    result = {}
    for category in categories:
        malay = [w.strip() for w in MALAY_KEYWORDS.get(category.name, "").split(",") if w.strip()]
        result[category.name] = category.keyword_list + malay
    return result


def predict_category(text, categories, use_reviewed=True):
    model = _model(reviewed_examples() if use_reviewed else ())
    return model.predict(text, category_keywords(categories))
