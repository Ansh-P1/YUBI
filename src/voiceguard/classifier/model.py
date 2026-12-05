"""One calibrated logistic regression per violation type, compiled for serving.

scikit-learn's CalibratedClassifierCV predicts through Python objects per type
and per fold. The compiled scorer stacks all coefficients into one matrix and
does a single sparse multiply; tests assert numerical parity.
"""

import hashlib
import pickle
from pathlib import Path

import numpy as np
from scipy.special import expit
from sklearn.calibration import CalibratedClassifierCV
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedGroupKFold

from ..taxonomy import CLASSIFIER_TYPES
from .features import Example, Featurizer

FOLDS = 3


class ViolationModel:
    def __init__(self, seed: int = 42) -> None:
        self.seed = seed
        self.featurizer = Featurizer()
        self.version = "untrained"

    def fit(self, examples: list[Example], labels: list[set[str]]) -> "ViolationModel":
        self.featurizer.fit(examples)
        features = self.featurizer.transform(examples)
        # Identical sentences stay in one fold, so calibration is not fitted on repeats.
        groups = np.array([f"{e.agent}|{e.previous_customer}" for e in examples])
        self.estimators = {}
        for vtype in CLASSIFIER_TYPES:
            y = np.array([vtype.value in found for found in labels], dtype=int)
            splitter = StratifiedGroupKFold(n_splits=FOLDS, shuffle=True, random_state=self.seed)
            estimator = CalibratedClassifierCV(
                LogisticRegression(class_weight="balanced", C=4.0, max_iter=2000, random_state=self.seed),
                method="sigmoid", cv=list(splitter.split(features, y, groups)))
            self.estimators[vtype] = estimator.fit(features, y)
        self._compile()
        # Reference set for novelty detection: every distinct agent sentence seen in training.
        distinct = sorted({e.agent for e in examples})
        self.reference = self.featurizer.chars.transform(distinct).T.tocsr()
        return self

    def _compile(self) -> None:
        folds = [c for t in CLASSIFIER_TYPES for c in self.estimators[t].calibrated_classifiers_]
        self.weights = np.column_stack([c.estimator.coef_[0] for c in folds])
        self.intercepts = np.array([c.estimator.intercept_[0] for c in folds])
        self.slope = np.array([c.calibrators[0].a_ for c in folds])
        self.offset = np.array([c.calibrators[0].b_ for c in folds])

    def predict(self, examples: list[Example]) -> np.ndarray:
        """Probabilities, shape (len(examples), len(CLASSIFIER_TYPES))."""
        if not examples:
            return np.zeros((0, len(CLASSIFIER_TYPES)))
        decision = self.featurizer.transform(examples) @ self.weights + self.intercepts
        proba = expit(-(self.slope * decision + self.offset))
        return proba.reshape(len(examples), len(CLASSIFIER_TYPES), FOLDS).mean(axis=2)

    def familiarity(self, examples: list[Example]) -> np.ndarray:
        """Highest cosine similarity of each agent turn to any training sentence (0..1)."""
        if not examples:
            return np.zeros(0)
        rows = self.featurizer.chars.transform([e.agent for e in examples])
        return (rows @ self.reference).max(axis=1).toarray().ravel()

    def predict_sklearn(self, examples: list[Example]) -> np.ndarray:
        """Reference path used for parity tests and the speed benchmark."""
        features = self.featurizer.transform(examples)
        return np.column_stack(
            [self.estimators[t].predict_proba(features)[:, 1] for t in CLASSIFIER_TYPES])

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(pickle.dumps(self))

    @staticmethod
    def load(path: Path) -> "ViolationModel":
        """Load an artifact this project built. Never point this at an untrusted file."""
        payload = Path(path).read_bytes()
        model = pickle.loads(payload)
        model.version = "sha256:" + hashlib.sha256(payload).hexdigest()[:16]
        return model
