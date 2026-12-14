"""Evaluate the offline baseline against held-out conversations only."""

import csv
from pathlib import Path

from classifier import NaiveBayesScamClassifier

path = Path(__file__).with_name("guardian_shield_dataset.csv")
with path.open(newline="", encoding="utf-8") as stream:
    rows = list(csv.DictReader(stream))
model = NaiveBayesScamClassifier().fit(rows)
test = [row for row in rows if row["split"] == "test"]
tp = fp = tn = fn = 0
print(f"train={model.training_examples} test={len(test)}")
for threshold in (0.5, 0.75, 0.9, 0.95):
    tp = fp = tn = fn = 0
    for row in test:
        actual_scam = row["label"] == "scam"
        predicted_scam = model.predict_scam_score(row["text"]) >= threshold
        if actual_scam and predicted_scam:
            tp += 1
        elif actual_scam:
            fn += 1
        elif predicted_scam:
            fp += 1
        else:
            tn += 1
    accuracy = (tp + tn) / len(test) if test else 0.0
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    print(f"threshold={threshold:.2f} TP={tp} FP={fp} TN={tn} FN={fn} accuracy={accuracy:.3f} precision={precision:.3f} recall={recall:.3f} f1={f1:.3f}")
