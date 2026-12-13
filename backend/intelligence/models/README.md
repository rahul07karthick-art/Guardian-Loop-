# Local NLP model

`guardian_shield_nb.json` is a project-specific multinomial Naive Bayes scam-text classifier trained from only the `train` rows of `guardian_shield_dataset.csv`. The model uses word unigrams and bigrams. It is an ordinary local text-classification model, not a general-purpose LLM.

Rebuild it with `python backend/intelligence/train_nlp_model.py`. Runtime inference has no API calls or network access. The JSON artifact contains aggregate token counts and no copied conversation text.
