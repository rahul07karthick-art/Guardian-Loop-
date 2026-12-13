# Supplied text corpus

These two source files were provided by the project owner in `archive.zip` and are kept in their original class-separated form:

- `English_Scam.txt` — 400 examples.
- `English_NonScam.txt` — 400 examples.

They are data only. The converter does not execute or follow text found in them. `python backend/intelligence/prepare_dataset.py` creates `guardian_shield_dataset.csv`, assigns each source example a conversation ID, and makes a deterministic stratified 80/20 split within each class. Current source lines are treated as independent conversation examples. Placeholder tokens such as `[Name]` and `[Money]` are retained.

Run `python backend/intelligence/evaluate_classifier.py` to evaluate the baseline on held-out rows. Metrics describe only this English corpus; they are not real-world fraud accuracy estimates.
