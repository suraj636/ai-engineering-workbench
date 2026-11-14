# ML

Classical machine-learning and NLP pipelines: data preparation, model training, evaluation, serialization, and inference.

| Project | Source | Purpose | Status |
|---|---|---|---|
| [supervised](supervised) | [GitHub](https://github.com/suraj636/Financial--AI-Pipelines) | Two scikit-learn supervised pipelines — credit-risk classification (Gradient Boosting) and credit-score regression (Random Forest) — with preprocessing, baselines, metrics, joblib artifacts, and inference scripts. | Implemented |
| [unsupervised](unsupervised) | [GitHub](https://github.com/suraj636/Financial--AI-Pipelines) | K-Means customer-segmentation pipeline with preprocessing, silhouette / Calinski-Harabasz / Davies-Bouldin metrics, a joblib artifact, and an inference script. | Implemented |
| [nlp/comment-polarity-analyzer](nlp/comment-polarity-analyzer) | [GitHub](https://github.com/suraj636/CommentPolarityAnalyzer) | TensorFlow/Keras BiLSTM multi-label toxic-comment classifier trained on Jigsaw data, with a Gradio demo. | Implemented |
| [nlp/sentiment-analysis-social-media](nlp/sentiment-analysis-social-media) | [GitHub](https://github.com/suraj636/SentimentAnalysisOnSocialMediaPosts) | Depression-text classification using NLTK preprocessing, TF-IDF features, and Naive Bayes/Random Forest models. | Implemented |
| [nlp/textual-analysis-articles](nlp/textual-analysis-articles) | [GitHub](https://github.com/suraj636/TextualAnalysisOnArticles) | Web-scraping and NLP text analytics pipeline computing sentiment polarity, readability (Fog Index), word statistics, and pronoun counts into a structured CSV. | Implemented |
| [recommenders/recommendation-systems](recommenders/recommendation-systems) | [GitHub](https://github.com/suraj636/Recommendation_Systems) | Two recommender notebooks: movie content similarity with CountVectorizer and cosine similarity, plus a book popularity/collaborative-filtering recommender. | Implemented |

## Subcategories

- `supervised/` — labelled-data workflows: classification and regression.
- `unsupervised/` — unlabelled-data workflows: clustering and segmentation.
- `nlp/` — task-specific natural-language processing pipelines.
- `recommenders/` — recommendation and ranking systems.

## Note on provenance

`supervised/` and `unsupervised/` are two halves of a single upstream project ([Financial--AI-Pipelines](https://github.com/suraj636/Financial--AI-Pipelines)). They are split here so that each folder holds one learning paradigm and keeps its own `weights/` directory for trained artifacts.
