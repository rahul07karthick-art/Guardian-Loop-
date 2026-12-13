"""Convert the supplied class-separated text files into a stratified CSV."""

from __future__ import annotations

import csv
from pathlib import Path
import random
import re

ROOT = Path(__file__).with_name("datasets")
OUT = Path(__file__).with_name("guardian_shield_dataset.csv")
SOURCES = (("English_Scam.txt", "scam"), ("English_NonScam.txt", "non-scam"))
SEED = 20261213


def read_examples(filename: str, label: str) -> list[dict[str, str]]:
    path = ROOT / filename
    examples = []
    for line_number, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), start=1):
        text = raw.strip()
        if not text:
            continue
        text = re.sub(r"^\d+\.\s*", "", text)
        examples.append({"text": text, "label": label,
                         "conversation_id": f"{label.replace('-', '_')}_{len(examples) + 1:04d}",
                         "source_file": filename, "source_line": str(line_number)})
    return examples


def prepare() -> int:
    all_rows = []
    for filename, label in SOURCES:
        examples = read_examples(filename, label)
        if len(examples) != 400:
            raise ValueError(f"Expected 400 examples in {filename}; found {len(examples)}")
        random.Random(f"{SEED}:{label}").shuffle(examples)
        cutoff = int(len(examples) * 0.8)
        for index, row in enumerate(examples):
            row["split"] = "train" if index < cutoff else "test"
            row["synthetic"] = "false"
            all_rows.append(row)
    random.Random(SEED).shuffle(all_rows)
    with OUT.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["conversation_id", "split", "label", "text", "source_file", "source_line", "synthetic"])
        writer.writeheader()
        writer.writerows(all_rows)
    return len(all_rows)


if __name__ == "__main__":
    print(f"prepared {prepare()} examples in {OUT}")
