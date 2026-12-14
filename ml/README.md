# 📈 ML

Classical machine-learning and NLP pipelines: data preparation, model training, evaluation, serialization, and inference.

Six projects. Most follow one shape — **load → preprocess → baseline → train → validate → serialise → infer** — and each persists the fitted `Pipeline`, not just the model, so inference scales and encodes exactly the way training did.

---

## 🗂 Folder structure

```text
ml/
├── supervised/
│   ├── classification/                # Gradient Boosting — credit risk
│   ├── regression/                    # Random Forest — credit score
│   ├── inference/                     # prediction scripts
│   └── weights/                       # joblib artifacts (created on first run)
│
├── unsupervised/
│   ├── clustering/                    # K-Means — customer segmentation
│   ├── inference/                     # prediction script
│   └── weights/                       # joblib artifacts (created on first run)
│
├── nlp/
│   ├── comment-polarity-analyzer/     # Keras BiLSTM, multi-label
│   ├── sentiment-analysis-social-media/  # NLTK + TF-IDF → NB / RF
│   └── textual-analysis-articles/     # scraping + readability analytics
│
└── recommenders/
    └── recommendation-systems/        # notebooks + FastAPI studio
```

`supervised/` and `unsupervised/` are the two halves of a single upstream project, split so each folder holds one learning paradigm and keeps its own `weights/` directory.

---

## 📦 Projects

### 📈 [supervised](supervised/)

**Motive** — Show what "production model" actually means: a baseline you had to beat, a preprocessing graph that ships with the model, and metrics recorded next to the artifact.

**Result** — Two pipelines. **Credit-risk classification** on the OpenML `credit-g` dataset — Gradient Boosting at accuracy 0.79, F1 0.858, ROC AUC 0.816, against Logistic Regression and Decision Tree baselines. **Credit-score regression** on a synthetic fintech profile — Random Forest at R² 0.948, RMSE 11.76, MAE 8.49, against Ridge and Lasso. Each writes a `metrics.json` with the full parameter set and a joblib pipeline to `weights/`.

### 🎯 [unsupervised](unsupervised/)

**Motive** — Clustering has no test set, so it needs a different standard of proof: internal validation indices and a comparison against an alternative estimator.

**Result** — K-Means customer segmentation (k=4) on synthetic spending data, with silhouette 0.565, Calinski-Harabasz 927.8, and Davies-Bouldin 0.606, benchmarked against MiniBatchKMeans. StandardScaler is applied first because K-Means is distance-based and magnitude-sensitive.

### 🧪 [comment-polarity-analyzer](nlp/comment-polarity-analyzer/)

**Motive** — Toxicity is not a single label. This project exists to handle all six Jigsaw labels at once, where every comment can carry several simultaneously.

**Result** — A TensorFlow/Keras BiLSTM multi-label classifier over 159k Jigsaw comments. `TextVectorization` (200k tokens) → embedding → bidirectional LSTM → dense → 6 sigmoid outputs with binary cross-entropy. Evaluated with precision, recall, and categorical accuracy over the held-out split, then served through a Gradio demo.

### 💭 [sentiment-analysis-social-media](nlp/sentiment-analysis-social-media/)

**Motive** — A TF-IDF pipeline is where most ML interview questions live — and where the metrics teach something specific: that accuracy can hide a terrible minority-class recall.

**Result** — NLTK preprocessing (lowercasing, URL and punctuation stripping, stop-word removal, Porter stemming) → TF-IDF with 2500 features. **MultinomialNB** reaches accuracy 0.933 but recall 0.345 — a visible failure on the minority class. **Random Forest** (300 trees) fixes it at accuracy 0.99, recall 0.923. Both the vectoriser and the model are pickled for reuse.

### 📄 [textual-analysis-articles](nlp/textual-analysis-articles/)

**Motive** — Not a model but a measurement pipeline: turn 100 raw web articles into a structured readability dataset.

**Result** — Scrapes 100 articles with requests + BeautifulSoup, then computes dictionary-based sentiment (polarity, subjectivity), readability (Fog Index, % complex words, syllables per word), sentence and word statistics, and pronoun counts, exporting all 15 columns to `Output_Data.csv`. Ships the input URL list, the output template, and the stop-word and sentiment dictionaries.

### 🎬 [recommendation-systems](recommenders/recommendation-systems/)

**Motive** — Two fundamentally different ways to recommend, side by side, so the trade-off between content-based and collaborative filtering is visible.

**Result** — **Movies**: tags built from overview, genres, keywords, top-3 cast, and director → `CountVectorizer` (5000 features) → full cosine-similarity matrix → top-5 recommendations. **Books**: popularity (min 250 ratings) plus item-item collaborative filtering over a user-book pivot (706×706) → top-4 recommendations. Ships a two-mode FastAPI studio over the real TMDB 5000 and Book-Crossing CSVs, with server-side search, match scores, and a responsive bento dashboard.

---

## 🔁 Shared patterns

| Pattern | Where it shows up |
|---|---|
| Baseline before production model | `evaluate_baselines()` in every `supervised/` pipeline |
| Ship the `Pipeline`, not the model | joblib artifact includes scaling and encoding |
| Metrics written beside the code | `metrics.json` in every `ml/` subfolder |
| Pass raw input at inference | scaling and encoding happen inside the artifact |
