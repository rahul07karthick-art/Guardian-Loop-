"""Train the local scam-text classifier from the project corpus' train split."""

from pathlib import Path

from classifier import NaiveBayesScamClassifier

ROOT = Path(__file__).parent
dataset = ROOT / "guardian_shield_dataset.csv"
artifact = ROOT / "models" / "guardian_shield_nb.json"
model = NaiveBayesScamClassifier.from_csv(dataset)
model.save(artifact)
print(f"trained local NLP model on {model.training_examples} training examples")
print(f"model artifact: {artifact}")
