# Unsupervised ML Pipelines

A self-contained unsupervised machine-learning pipeline designed for a fintech context. It demonstrates end-to-end MLOps best practices including data preprocessing, model selection, baseline evaluation, cluster validation, and production model serialization.

> **Provenance.** This folder is the unlabelled-data half of the upstream project [Financial--AI-Pipelines](https://github.com/suraj636/Financial--AI-Pipelines). Its supervised counterparts (Gradient Boosting classification and Random Forest regression) live in [`../supervised/`](../supervised).

## 🚀 Architecture & Process Flow

Using `scikit-learn`:

1. **Data Preprocessing**: Features are scaled with `StandardScaler` — required because K-Means relies on Euclidean distance and is sensitive to feature magnitude. This is bundled into a `Pipeline`.
2. **Baseline Evaluation**: Alternative clustering estimators (MiniBatchKMeans) are trained first to establish a performance baseline.
3. **Production Model Training**: The selected estimator (K-Means with k-means++ initialisation) is trained.
4. **Validation**: Cluster quality is measured with the Silhouette Score, Calinski-Harabasz Index, and Davies-Bouldin Index.
5. **Serialization**: The entire `Pipeline` (preprocessing + model) is saved to disk as a `.joblib` file in the `weights/` directory, alongside a `metrics.json` file detailing the model's parameters and performance.
6. **Inference**: The testing script loads the `Pipeline` and passes *raw* input data directly into it, allowing the pipeline to handle scaling automatically during inference.

---

## 🧠 Model & Use Case

### Clustering (Customer Segmentation)

* **Goal**: Unsupervised grouping of users into distinct "personas" based on spending habits for targeted credit card marketing.
* **Dataset**: Synthetically generated clusters (`make_blobs`) representing `annual_income` and `spending_score` (1-100).
* **Final Model**: K-Means Clustering (k=4 segments)
* **Key Metrics**:
  * Silhouette Score: ~0.565
  * Calinski-Harabasz Index: ~927.7
  * Davies-Bouldin Index: ~0.605

---

## 📁 Repository Structure

- `clustering/`: Customer Segmentation training script and metrics.
- `inference/`: Script to test the trained pipeline by feeding it raw data samples.
- `weights/`: Directory where the trained `.joblib` model pipeline is saved. Created automatically on first training run.

---

## ⚙️ Setup & Execution

1. **Install dependencies**:
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```

2. **Train the model**:
   ```bash
   python clustering/train.py
   ```

3. **Run inference** (requires the training step to have been run first):
   ```bash
   python inference/test_clustering.py
   ```
