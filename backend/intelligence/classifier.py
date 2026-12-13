"""Project-specific, standard-library Naive Bayes text classifier."""

from __future__ import annotations

from collections import Counter
import csv
import json
import math
from pathlib import Path
import re

_TOKEN = re.compile(r"[a-zA-Z\u0B80-\u0BFF\u0900-\u097F]+|\d+")


class NaiveBayesScamClassifier:
    """Multinomial NB baseline; probabilities are ranking scores, not fraud odds."""

    def __init__(self):
        self.docs = Counter()
        self.tokens = {"scam": Counter(), "benign": Counter()}
        self.vocabulary: set[str] = set()

    @staticmethod
    def tokenize(text: str) -> list[str]:
        words = [token.lower() for token in _TOKEN.findall(text)]
        return words + [f"{left} {right}" for left, right in zip(words, words[1:])]

    def fit(self, rows: list[dict[str, str]]) -> "NaiveBayesScamClassifier":
        self.docs.clear()
        self.vocabulary.clear()
        self.tokens = {"scam": Counter(), "benign": Counter()}
        # Test conversations are explicitly excluded, regardless of row ordering.
        for row in rows:
            if row.get("split") != "train":
                continue
            label = row.get("class", row.get("label_class", row.get("label", "")))
            normalized = label.strip().lower().replace("_", "-").replace(" ", "-")
            label = "benign" if normalized in {"benign", "normal", "non-scam", "nonscam", "nonfraud"} else "scam"
            words = self.tokenize(row.get("text", ""))
            self.docs[label] += 1
            self.tokens[label].update(words)
            self.vocabulary.update(words)
        return self

    @classmethod
    def from_csv(cls, path: str | Path) -> "NaiveBayesScamClassifier":
        with Path(path).open(newline="", encoding="utf-8") as stream:
            return cls().fit(list(csv.DictReader(stream)))

    @property
    def training_examples(self) -> int:
        return sum(self.docs.values())

    def predict_scam_score(self, text: str) -> float:
        if not self.vocabulary:
            return 0.5
        words = self.tokenize(text)
        vocab_size = len(self.vocabulary)
        scores = {}
        for label in ("scam", "benign"):
            prior = (self.docs[label] + 1) / (sum(self.docs.values()) + 2)
            total = sum(self.tokens[label].values())
            score = math.log(prior)
            for word in words:
                score += math.log((self.tokens[label][word] + 1) / (total + vocab_size + 1))
            scores[label] = score
        delta = max(-40.0, min(40.0, scores["scam"] - scores["benign"]))
        return 1.0 / (1.0 + math.exp(-delta))

    def to_dict(self) -> dict:
        return {
            "model_type": "multinomial_naive_bayes_word_unigram_bigram",
            "model_version": 1,
            "training_examples": self.training_examples,
            "document_counts": dict(self.docs),
            "token_counts": {label: dict(counts) for label, counts in self.tokens.items()},
        }

    def save(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.to_dict(), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> "NaiveBayesScamClassifier":
        value = json.loads(Path(path).read_text(encoding="utf-8"))
        if value.get("model_type") != "multinomial_naive_bayes_word_unigram_bigram" or value.get("model_version") != 1:
            raise ValueError("unsupported local NLP model artifact")
        model = cls()
        model.docs = Counter(value["document_counts"])
        model.tokens = {label: Counter(value["token_counts"].get(label, {})) for label in ("scam", "benign")}
        model.vocabulary = set(model.tokens["scam"]) | set(model.tokens["benign"])
        if sum(model.docs.values()) != value.get("training_examples"):
            raise ValueError("NLP model artifact training count is inconsistent")
        return model


_DEFAULT: NaiveBayesScamClassifier | None = None


def default_classifier() -> NaiveBayesScamClassifier:
    global _DEFAULT
    if _DEFAULT is None:
        model_path = Path(__file__).with_name("models") / "guardian_shield_nb.json"
        dataset = Path(__file__).with_name("guardian_shield_dataset.csv")
        if model_path.exists():
            _DEFAULT = NaiveBayesScamClassifier.load(model_path)
        elif dataset.exists():
            _DEFAULT = NaiveBayesScamClassifier.from_csv(dataset)
        else:
            _DEFAULT = NaiveBayesScamClassifier()
    return _DEFAULT
