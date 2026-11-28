"""
Decision Tree classification on the DevScope warehouse
======================================================
Goal   : predict whether a developer earns ABOVE the median salary (1) or not (0)
Data   : read from the STAR SCHEMA (fact + dimensions), not from the raw CSV
Models : (A) CART decision tree implemented FROM SCRATCH (Gini impurity, greedy binary splits)
         (B) scikit-learn DecisionTreeClassifier tuned with 5-fold cross-validation
Run    : python ml/decision_tree.py      (after etl/build_warehouse.py)
"""
import json
import sqlite3
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import (accuracy_score, confusion_matrix, f1_score, precision_score, recall_score,
                             roc_auc_score)
from sklearn.model_selection import GridSearchCV, train_test_split
from sklearn.tree import DecisionTreeClassifier, export_text, plot_tree

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
OUT.mkdir(exist_ok=True)
RNG = 42

# ------------------------------------------------------------------ 1. data from the warehouse
con = sqlite3.connect(ROOT / "warehouse" / "devscope_dw.db")
df = pd.read_sql("""
    SELECT f.annual_comp_usd, f.years_coding_pro, f.years_coding, f.num_languages_used, f.num_databases_used,
           f.num_devtypes, c.country, c.continent, e.education_group, w.employment_type, w.remote_work,
           w.org_size_group, w.main_branch, d.age_group
    FROM fact_response f
    JOIN dim_country c USING(country_key) JOIN dim_education e USING(education_key)
    JOIN dim_work w USING(work_key) JOIN dim_demographic d USING(demographic_key)
    WHERE f.annual_comp_usd > 0""", con)
cap = df.annual_comp_usd.quantile(0.95)
df = df[df.annual_comp_usd <= cap].copy()
median = df.annual_comp_usd.median()
df["high_salary"] = (df.annual_comp_usd > median).astype(int)
print(f"rows = {len(df):,} | outlier cap (p95) = {cap:,.0f} | median threshold = {median:,.0f} USD")
print("class balance:", df.high_salary.value_counts(normalize=True).round(3).to_dict())

# ------------------------------------------------------------------ 2. feature engineering
top_countries = df.country.value_counts().head(10).index
X = pd.DataFrame(index=df.index)
X["years_coding_pro"] = df.years_coding_pro.fillna(df.years_coding_pro.median())
X["years_coding"] = df.years_coding.fillna(df.years_coding.median())
X["num_languages_used"] = df.num_languages_used
X["num_databases_used"] = df.num_databases_used
X["num_devtypes"] = df.num_devtypes
for c in top_countries:
    X["country=" + c.split(" of ")[0][:22]] = (df.country == c).astype(int)
for col in ["continent", "education_group", "employment_type", "remote_work", "org_size_group", "age_group"]:
    for v in sorted(df[col].unique()):
        if v in ("Unknown",):
            continue
        X[f"{col}={v}"] = (df[col] == v).astype(int)
y = df.high_salary.values
feature_names = list(X.columns)
X_train, X_test, y_train, y_test = train_test_split(X.values.astype(float), y, test_size=0.25,
                                                    random_state=RNG, stratify=y)
print(f"features = {X.shape[1]} | train = {len(X_train):,} | test = {len(X_test):,}")


# ------------------------------------------------------------------ 3A. CART FROM SCRATCH
class Node:
    __slots__ = ("feature", "threshold", "left", "right", "pred", "proba", "n", "gini")

    def __init__(self, **kw):
        for k in self.__slots__:
            setattr(self, k, kw.get(k))


def gini(y):
    if len(y) == 0:
        return 0.0
    p = y.mean()
    return 2 * p * (1 - p)           # binary Gini = 1 - p^2 - (1-p)^2


class DecisionTreeScratch:
    """Greedy top-down CART. At every node it tries every feature/threshold, keeps the split with the
    largest Gini gain, recurses until max_depth / min_samples_leaf / pure node (pre-pruning)."""

    def __init__(self, max_depth=5, min_samples_leaf=50):
        self.max_depth, self.min_samples_leaf = max_depth, min_samples_leaf

    def fit(self, X, y, names):
        self.names = names
        self.root = self._grow(X, y, 0)
        return self

    def _best_split(self, X, y):
        n, parent = len(y), gini(y)
        best = (0.0, None, None)                         # gain, feature, threshold
        for j in range(X.shape[1]):
            order = np.argsort(X[:, j], kind="mergesort")
            xs, ys = X[order, j], y[order]
            csum = np.cumsum(ys)
            idx = np.nonzero(xs[1:] != xs[:-1])[0]       # candidate cut points
            if idx.size == 0:
                continue
            nl = idx + 1
            nr = n - nl
            ok = (nl >= self.min_samples_leaf) & (nr >= self.min_samples_leaf)
            if not ok.any():
                continue
            idx, nl, nr = idx[ok], nl[ok], nr[ok]
            pl = csum[idx] / nl
            pr = (csum[-1] - csum[idx]) / nr
            weighted = (nl * 2 * pl * (1 - pl) + nr * 2 * pr * (1 - pr)) / n
            gain = parent - weighted
            k = gain.argmax()
            if gain[k] > best[0]:
                best = (gain[k], j, (xs[idx[k]] + xs[idx[k] + 1]) / 2)
        return best

    def _grow(self, X, y, depth):
        node = Node(n=len(y), gini=gini(y), proba=float(y.mean()), pred=int(y.mean() >= 0.5))
        if depth >= self.max_depth or len(y) < 2 * self.min_samples_leaf or node.gini == 0:
            return node
        gain, j, t = self._best_split(X, y)
        if j is None or gain < 1e-5:
            return node
        mask = X[:, j] <= t
        node.feature, node.threshold = j, t
        node.left = self._grow(X[mask], y[mask], depth + 1)
        node.right = self._grow(X[~mask], y[~mask], depth + 1)
        return node

    def _predict_row(self, x):
        nd = self.root
        while nd.feature is not None:
            nd = nd.left if x[nd.feature] <= nd.threshold else nd.right
        return nd.proba

    def predict_proba(self, X):
        return np.array([self._predict_row(x) for x in X])

    def predict(self, X):
        return (self.predict_proba(X) >= 0.5).astype(int)

    def rules(self, node=None, depth=0):
        """Human-readable IF/ELSE rules. One-hot (0/1) features are printed as  feature = No / Yes."""
        node = node or self.root
        pad = "|   " * depth
        if node.feature is None:
            return f"{pad}-> {'HIGH' if node.pred else 'LOW '} salary  (p_high={node.proba:.2f}, n={node.n})\n"
        nm, thr = self.names[node.feature], node.threshold
        if thr == 0.5:                                   # binary indicator column
            yes, no = f"{nm} = YES", f"{nm} = NO"
            left_txt, right_txt = no, yes                # value 0 goes left, 1 goes right
        else:
            left_txt, right_txt = f"{nm} <= {thr:.1f}", f"{nm} > {thr:.1f}"
        s = f"{pad}[node n={node.n}, gini={node.gini:.3f}]  split on {nm}\n"
        s += f"{pad}IF {left_txt}:\n" + self.rules(node.left, depth + 1)
        s += f"{pad}IF {right_txt}:\n" + self.rules(node.right, depth + 1)
        return s

    def importances(self):
        imp = np.zeros(len(self.names))

        def walk(nd):
            if nd.feature is None:
                return
            imp[nd.feature] += nd.n * nd.gini - nd.left.n * nd.left.gini - nd.right.n * nd.right.gini
            walk(nd.left), walk(nd.right)
        walk(self.root)
        return imp / imp.sum()


def metrics(y_true, y_pred, proba):
    return {"accuracy": accuracy_score(y_true, y_pred), "precision": precision_score(y_true, y_pred),
            "recall": recall_score(y_true, y_pred), "f1": f1_score(y_true, y_pred),
            "roc_auc": roc_auc_score(y_true, proba)}


print("\n[A] CART from scratch ...")
scratch = DecisionTreeScratch(max_depth=5, min_samples_leaf=50).fit(X_train, y_train, feature_names)
m_scratch = metrics(y_test, scratch.predict(X_test), scratch.predict_proba(X_test))
print({k: round(v, 4) for k, v in m_scratch.items()})

# ------------------------------------------------------------------ 3B. scikit-learn + cross-validation
print("\n[B] scikit-learn tree + GridSearchCV ...")
grid = GridSearchCV(DecisionTreeClassifier(random_state=RNG),
                    {"max_depth": [3, 4, 5, 6, 8, 10], "min_samples_leaf": [20, 50, 100], "criterion": ["gini", "entropy"]},
                    cv=5, scoring="accuracy", n_jobs=-1).fit(X_train, y_train)
best = grid.best_estimator_
print("best params:", grid.best_params_, "| CV accuracy:", round(grid.best_score_, 4))
sk_pred, sk_proba = best.predict(X_test), best.predict_proba(X_test)[:, 1]
m_sk = metrics(y_test, sk_pred, sk_proba)
print({k: round(v, 4) for k, v in m_sk.items()})
baseline = max(y_test.mean(), 1 - y_test.mean())
print(f"majority-class baseline accuracy = {baseline:.4f}")

# ------------------------------------------------------------------ 4. outputs
imp_sk = pd.Series(best.feature_importances_, index=feature_names).sort_values(ascending=False)
imp_sc = pd.Series(scratch.importances(), index=feature_names).sort_values(ascending=False)
imp_sk.head(15).to_csv(OUT / "dt_feature_importance_sklearn.csv", header=["importance"])
imp_sc.head(15).to_csv(OUT / "dt_feature_importance_scratch.csv", header=["importance"])

report = f"""DECISION TREE REPORT  -  DevScope Data Warehouse
================================================
Target      : high_salary = annual compensation > median ({median:,.0f} USD), outliers above p95 ({cap:,.0f} USD) removed
Samples     : {len(df):,}   (train {len(X_train):,} / test {len(X_test):,}, stratified)
Features    : {len(feature_names)}  (numeric experience/usage counts + one-hot country, continent, education, employment, remote, org size, age)

[A] CART FROM SCRATCH (Gini, max_depth=5, min_samples_leaf=50)
{json.dumps({k: round(v, 4) for k, v in m_scratch.items()}, indent=2)}

[B] SCIKIT-LEARN (GridSearchCV 5-fold)  best params = {grid.best_params_}
CV accuracy = {grid.best_score_:.4f}
{json.dumps({k: round(v, 4) for k, v in m_sk.items()}, indent=2)}

Majority-class baseline accuracy = {baseline:.4f}

Confusion matrix (sklearn, rows=actual, cols=predicted [low, high]):
{confusion_matrix(y_test, sk_pred)}

TOP FEATURES (sklearn)
{imp_sk.head(10).round(4).to_string()}

DECISION RULES - from-scratch tree
{scratch.rules()}
DECISION RULES - sklearn tree (depth limited to 4 for reading)
{export_text(DecisionTreeClassifier(max_depth=4, min_samples_leaf=best.min_samples_leaf, random_state=RNG).fit(X_train, y_train), feature_names=feature_names)}
"""
(OUT / "decision_tree_report.txt").write_text(report)
json.dump({"scratch": m_scratch, "sklearn": m_sk, "baseline_accuracy": baseline, "best_params": grid.best_params_,
           "cv_accuracy": grid.best_score_, "median_threshold_usd": median, "cap_usd": cap,
           "n_samples": int(len(df))}, open(OUT / "dt_metrics.json", "w"), indent=2, default=float)

plt.rcParams.update({"figure.dpi": 130, "axes.spines.top": False, "axes.spines.right": False, "font.size": 9})
# tree picture (depth 3 for legibility)
viz = DecisionTreeClassifier(max_depth=3, min_samples_leaf=best.min_samples_leaf, random_state=RNG).fit(X_train, y_train)
fig, ax = plt.subplots(figsize=(20, 8))
plot_tree(viz, feature_names=feature_names, class_names=["LOW", "HIGH"], filled=True, rounded=True, fontsize=8,
          proportion=False, impurity=True, ax=ax)
ax.set_title("Decision tree (depth 3 view) - will a developer earn above the median salary?")
plt.tight_layout(); plt.savefig(OUT / "dt_tree.png"); plt.close()

# feature importance
fig, ax = plt.subplots(figsize=(7, 4.5))
imp_sk.head(10)[::-1].plot.barh(ax=ax, color="#4f7cff"); ax.set_title("Top 10 feature importances (sklearn tree)")
plt.tight_layout(); plt.savefig(OUT / "dt_feature_importance.png"); plt.close()

# depth curve (under/over-fitting)
depths = range(1, 16)
tr, te = [], []
for d in depths:
    t = DecisionTreeClassifier(max_depth=d, min_samples_leaf=best.min_samples_leaf, random_state=RNG).fit(X_train, y_train)
    tr.append(t.score(X_train, y_train)); te.append(t.score(X_test, y_test))
fig, ax = plt.subplots(figsize=(6.5, 4))
ax.plot(depths, tr, "o-", label="train", color="#e5566d"); ax.plot(depths, te, "o-", label="test", color="#4f7cff")
ax.axhline(baseline, ls="--", color="gray", label="majority baseline"); ax.set_xlabel("max_depth"); ax.set_ylabel("accuracy")
ax.set_title("Depth vs accuracy (overfitting check)"); ax.legend()
plt.tight_layout(); plt.savefig(OUT / "dt_depth_curve.png"); plt.close()

# confusion matrix
cm = confusion_matrix(y_test, sk_pred)
fig, ax = plt.subplots(figsize=(4, 3.5)); ax.imshow(cm, cmap="Blues")
for i in range(2):
    for j in range(2):
        ax.text(j, i, f"{cm[i, j]:,}", ha="center", va="center", color="white" if cm[i, j] > cm.max() / 2 else "black")
ax.set_xticks([0, 1]); ax.set_xticklabels(["low", "high"]); ax.set_yticks([0, 1]); ax.set_yticklabels(["low", "high"])
ax.set_xlabel("predicted"); ax.set_ylabel("actual"); ax.set_title("Confusion matrix (test)")
plt.tight_layout(); plt.savefig(OUT / "dt_confusion_matrix.png"); plt.close()
print("\nSaved report + charts to", OUT)
