# ML Pipelines

Classical machine-learning and NLP pipelines: data preparation, model training, evaluation, serialization, and inference.

| Project | What it does | Stack | Status |
|---|---|---|---|
| [financial/financial-ai-pipelines](financial/financial-ai-pipelines) | Three scikit-learn pipelines for credit-risk classification, credit-score regression, and customer segmentation, with preprocessing, baselines, metrics, joblib artifacts, and inference scripts. | scikit-learn · pandas · joblib | Implemented |
| [nlp/comment-polarity-analyzer](nlp/comment-polarity-analyzer) | TensorFlow/Keras BiLSTM multi-label toxic-comment classifier trained on Jigsaw data, with a Gradio demo. | TensorFlow/Keras · Gradio | Implemented |
| [nlp/sentiment-analysis-social-media](nlp/sentiment-analysis-social-media) | Depression-text classification using NLTK preprocessing, TF-IDF features, and Naive Bayes/Random Forest models. | NLTK · scikit-learn · pandas | Implemented |
| [nlp/textual-analysis-articles](nlp/textual-analysis-articles) | Web-scraping and NLP text analytics pipeline computing sentiment polarity, readability (Fog Index), word statistics, and pronoun counts into a structured CSV. | BeautifulSoup · NLTK · pandas | Implemented |
| [recommenders/recommendation-systems](recommenders/recommendation-systems) | Two recommender notebooks (TMDB content similarity and Book-Crossing collaborative filtering) plus a two-mode FastAPI studio that searches ~4,800 movies and ~3,000 books on the real datasets. | scikit-learn · pandas · FastAPI | Implemented |

## Subcategories

- `financial/` — financial-services ML workflows.
- `nlp/` — task-specific natural-language processing pipelines.
- `recommenders/` — recommendation and ranking systems.
