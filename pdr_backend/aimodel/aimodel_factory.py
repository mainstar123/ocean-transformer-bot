import copy
import logging
from typing import Optional
import warnings

import numpy as np
from enforce_typing import enforce_types
from imblearn.over_sampling import SMOTE, RandomOverSampler  # type: ignore[import-untyped]
from sklearn.calibration import CalibratedClassifierCV
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.gaussian_process import (
    GaussianProcessClassifier,
    GaussianProcessRegressor,
)
from sklearn.linear_model import (
    ElasticNet,
    Lasso,
    LinearRegression,
    LogisticRegression,
    Ridge,
)
from sklearn.preprocessing import StandardScaler
from sklearn.svm import LinearSVC
from xgboost import XGBClassifier, XGBRegressor

from pdr_backend.aimodel.aimodel import Aimodel
from pdr_backend.ppss.aimodel_ss import AimodelSS

# Try to import Keras models (optional dependency)
try:
    from pdr_backend.aimodel.keras_wrapper import (
        KerasClassifierWrapper,
        CNNLSTMClassifierWrapper,
        build_cnn_gru_model,
        build_lstm_model,
    )
    KERAS_AVAILABLE = True
except ImportError:
    KERAS_AVAILABLE = False

logger = logging.getLogger("aimodel_factory")


@enforce_types
class AimodelFactory:
    def __init__(self, aimodel_ss: AimodelSS, autoregressive_n: Optional[int] = None):
        self.ss = aimodel_ss
        self.autoregressive_n = autoregressive_n

    def build(
        self,
        X: np.ndarray,
        ytrue: Optional[np.ndarray] = None,
        ycont: Optional[np.ndarray] = None,
        y_thr: Optional[float] = None,
        show_warnings: bool = True,
    ) -> Aimodel:
        """
        @description
          Train the model

        @arguments
          X -- 2d array of [sample_i, var_i]:cont_value -- model inputs

          ytrue -- 1d array of [sample_i]:bool_value -- classifier model outputs
          <or>
          ycont -- 1d array of [sample_i]:float_value -- regressor model outputs
          y_thr -- threshold value for True vs False

          show_warnings -- show warnings when building model?

        @return
          model -- Aimodel
        """
        # regressor, wrapped by classifier
        if self.ss.do_regr:
            return self._build_wrapped_regr(X, ycont, y_thr, show_warnings)  # type: ignore

        # direct classifier
        return self._build_direct_classif(X, ytrue, show_warnings)  # type: ignore

    def _build_wrapped_regr(
        self,
        X: np.ndarray,
        ycont: np.ndarray,
        y_thr: float,
        show_warnings: bool = True,
    ) -> Aimodel:
        ss = self.ss
        assert ss.do_regr
        assert ycont is not None
        assert X.shape[0] == ycont.shape[0], (X.shape[0], ycont.shape[0])
        do_constant = min(ycont) == max(ycont) or ss.approach == "RegrConstant"

        # weight newest sample 10x, and 2nd-newest sample 5x
        # - assumes that newest sample is at index -1, and 2nd-newest at -2
        n_repeat1, n_repeat2 = ss.weight_recent_n
        if do_constant or n_repeat1 == 0:
            pass
        else:
            xrecent1, xrecent2 = X[-1, :], X[-2, :]
            X = np.append(X, np.repeat(xrecent1[None], n_repeat1, axis=0), axis=0)
            X = np.append(X, np.repeat(xrecent2[None], n_repeat2, axis=0), axis=0)
            yrecent1, yrecent2 = ycont[-1], ycont[-2]
            ycont = np.append(ycont, [yrecent1] * n_repeat1)
            ycont = np.append(ycont, [yrecent2] * n_repeat2)

        # balance data
        if ss.balance_classes != "None":
            logger.warning("In regression, non-None balance_classes is useless")

        # scale inputs
        scaler = StandardScaler()
        scaler.fit(X)
        X_tr = scaler.transform(X)

        # in-place fit model
        if do_constant:
            sk_regr = DummyRegressor(strategy="constant", constant=ycont[0])
            _fit(sk_regr, X_tr, ycont, show_warnings)
            sk_regrs = [sk_regr]
        else:
            sk_regrs = []
            n_regrs = 10  # magic number
            for _ in range(n_regrs):
                N = len(ycont)
                I = np.random.choice(a=N, size=N, replace=True)
                X_tr_I, ycont_I = X_tr[I, :], ycont[I]
                sk_regr = _approach_to_skm(ss.approach, ss.seed, ss, self.autoregressive_n)
                _fit(sk_regr, X_tr_I, ycont_I, show_warnings)
                sk_regrs.append(sk_regr)

        # model
        model = Aimodel(scaler, sk_regrs, y_thr, None)

        if ss.calibrate_regr == "CurrentYval":
            current_yval = ycont[-1]
            current_yvalhat = model.predict_ycont(X)[-1]
            ycont_offset = current_yval - current_yvalhat
            model.set_ycont_offset(ycont_offset)

        # variable importances
        if self.ss.calc_imps:
            model.set_importance_per_var(X, ycont)

        # return
        return model

    # pylint: disable=too-many-statements
    def _build_direct_classif(
        self,
        X: np.ndarray,
        ytrue: np.ndarray,
        show_warnings: bool = True,
    ) -> Aimodel:
        ss = self.ss
        assert not ss.do_regr
        assert X.shape[0] == len(ytrue), (X.shape[0], len(ytrue))
        n_True, n_False = sum(ytrue), sum(np.invert(ytrue))
        smallest_n = min(n_True, n_False)
        
        # CRITICAL: Force CNN-LSTM for ClassifCNNLSTM approach (same as mainnet)
        # Even if data is constant, use CNN-LSTM to match mainnet behavior
        # Only use DummyClassifier if explicitly requested (ClassifConstant)
        force_cnn_lstm = (ss.approach == "ClassifCNNLSTM")
        do_constant = (smallest_n == 0) or ss.approach == "ClassifConstant"
        
        # Log warning if data is constant but we're forcing CNN-LSTM
        if smallest_n == 0 and force_cnn_lstm:
            logger.warning(
                "Training data has only one class (n_True=%d, n_False=%d). "
                "Forcing CNN-LSTM to match mainnet behavior (may have poor accuracy). "
                "Check your data preprocessing and ytrue generation.",
                n_True, n_False
            )
        elif do_constant and ss.approach != "ClassifConstant":
            logger.warning(
                "Training data has only one class (n_True=%d, n_False=%d). "
                "Falling back to DummyClassifier. This will result in 0%% accuracy. "
                "Check your data preprocessing and ytrue generation.",
                n_True, n_False
            )

        # initialize sk_classif (sklearn model)
        if do_constant and not force_cnn_lstm:
            # force two classes in sk_classif
            ytrue = copy.copy(ytrue)
            ytrue[0], ytrue[1] = True, False
            sk_classif = DummyClassifier(strategy="most_frequent")
        else:
            # Use CNN-LSTM even if data is constant (to match mainnet)
            sk_classif = _approach_to_skm(ss.approach, ss.seed, ss, self.autoregressive_n)
        if sk_classif is None:
            raise ValueError(ss.approach)

        # weight newest sample 10x, and 2nd-newest sample 5x
        # - assumes that newest sample is at index -1, and 2nd-newest at -2
        n_repeat1, n_repeat2 = ss.weight_recent_n
        if do_constant or n_repeat1 == 0:
            pass
        else:
            xrecent1, xrecent2 = X[-1, :], X[-2, :]
            X = np.append(X, np.repeat(xrecent1[None], n_repeat1, axis=0), axis=0)
            X = np.append(X, np.repeat(xrecent2[None], n_repeat2, axis=0), axis=0)
            yrecent1, yrecent2 = ytrue[-1], ytrue[-2]
            ytrue = np.append(ytrue, [yrecent1] * n_repeat1)
            ytrue = np.append(ytrue, [yrecent2] * n_repeat2)

        # scale inputs
        scaler = StandardScaler()
        scaler.fit(X)
        X = scaler.transform(X)

        # balance data
        if do_constant or ss.balance_classes == "None":
            pass
        elif smallest_n <= 5 or ss.balance_classes == "RandomOverSampler":
            #  random oversampling for minority class
            X, ytrue = RandomOverSampler().fit_resample(X, ytrue)
        elif ss.balance_classes == "SMOTE":
            #  generate synthetic samples for minority class
            # (SMOTE = Synthetic Minority Oversampling Technique)
            X, ytrue = SMOTE().fit_resample(X, ytrue)
        else:
            raise ValueError(ss.balance_classes)

        # calibrate output probabilities
        if do_constant or ss.calibrate_probs == "None":
            pass
        elif ss.calibrate_probs in [
            "CalibratedClassifierCV_Sigmoid",
            "CalibratedClassifierCV_Isotonic",
        ]:
            N = X.shape[0]
            method = ss.calibrate_probs_skmethod(N)  # 'sigmoid' or 'isotonic'
            cv = 5  # number of cv folds. magic number
            cv = min(smallest_n, cv)
            if cv > 1:
                sk_classif = CalibratedClassifierCV(
                    sk_classif,
                    method=method,
                    cv=cv,
                    ensemble=True,
                    n_jobs=-1,
                )
        else:
            raise ValueError(ss.calibrate_probs)

        # in-place fit model
        _fit(sk_classif, X, ytrue, show_warnings)

        # model
        model = Aimodel(scaler, None, None, sk_classif)

        # variable importances
        if self.ss.calc_imps:
            model.set_importance_per_var(X, ytrue)

        # return
        return model


@enforce_types
def _fit(skm, X, y, show_warnings: bool):
    """
    @description
      In-place fit a regressor or a classifier model

    @arguments
      skm -- sk_regr or sk_classif scikit-learn model
      X -- 2d array - model training inputs
      y -- ycont (if regr) or true (if classif) - model training outputs
      show_warnings -- show ConvergenceWarning etc?
    """
    if show_warnings:
        skm.fit(X, y)
        return

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        skm.fit(X, y)


@enforce_types
def _approach_to_skm(approach: str, seed: Optional[int], aimodel_ss=None, autoregressive_n: Optional[int] = None):
    # pylint: disable=too-many-return-statements
    if approach in ["ClassifConstant", "RegrConstant"]:
        raise ValueError("should have handled constants before this")

    # regressor approaches
    if approach == "RegrLinearLS":
        return LinearRegression()
    if approach == "RegrLinearLasso":
        return Lasso(random_state=seed)
    if approach == "RegrLinearRidge":
        return Ridge(random_state=seed)
    if approach == "RegrLinearElasticNet":
        return ElasticNet(random_state=seed)
    if approach == "RegrGaussianProcess":
        return GaussianProcessRegressor(random_state=seed)
    if approach == "RegrXgboost":
        return XGBRegressor(random_state=seed)

    # classifier approaches
    if approach == "ClassifLinearLasso":
        return LogisticRegression(
            penalty="l1", solver="liblinear", max_iter=1000, random_state=seed
        )
    if approach == "ClassifLinearLasso_Balanced":
        return LogisticRegression(
            penalty="l1",
            solver="liblinear",
            max_iter=1000,
            class_weight="balanced",
            random_state=seed,
        )
    if approach == "ClassifLinearRidge":
        return LogisticRegression(
            penalty="l2", solver="lbfgs", max_iter=1000, random_state=seed
        )
    if approach == "ClassifLinearRidge_Balanced":
        return LogisticRegression(
            penalty="l2",
            solver="lbfgs",
            max_iter=1000,
            class_weight="balanced",
            random_state=seed,
        )
    if approach == "ClassifLinearElasticNet":
        return LogisticRegression(
            penalty="elasticnet",
            l1_ratio=0.5,
            solver="saga",
            max_iter=1000,
            random_state=seed,
        )
    if approach == "ClassifLinearElasticNet_Balanced":
        return LogisticRegression(
            penalty="elasticnet",
            l1_ratio=0.5,
            solver="saga",
            max_iter=1000,
            class_weight="balanced",
            random_state=seed,
        )
    if approach == "ClassifLinearSVM":
        return LinearSVC(C=0.025, random_state=seed)
    if approach == "ClassifGaussianProcess":
        return GaussianProcessClassifier(random_state=seed)
    if approach == "ClassifXgboost":
        return XGBClassifier(random_state=seed)
    
    # Deep learning models (require TensorFlow)
    if approach == "ClassifCNNGru":
        if not KERAS_AVAILABLE:
            raise ImportError(
                "TensorFlow is required for CNN-GRU. Install with: pip install tensorflow"
            )
        return KerasClassifierWrapper(
            model_builder=build_cnn_gru_model,
            epochs=50,
            batch_size=32,
            verbose=0,
            random_state=seed
        )
    
    if approach == "ClassifLSTM":
        if not KERAS_AVAILABLE:
            raise ImportError(
                "TensorFlow is required for LSTM. Install with: pip install tensorflow"
            )
        return KerasClassifierWrapper(
            model_builder=build_lstm_model,
            epochs=50,
            batch_size=32,
            verbose=0,
            random_state=seed
        )
    
    if approach == "ClassifCNNLSTM":
        if not KERAS_AVAILABLE:
            raise ImportError(
                "TensorFlow is required for CNN-LSTM. Install with: pip install tensorflow"
            )
        # sequence_length should equal autoregressive_n from aimodel_data_ss
        # If None, the wrapper will infer it from input shape (tries 5, 10, 20, 30, 60)
        # For autoregressive_n=5, sequence_length should be 5
        if aimodel_ss is None:
            # Fallback to defaults if aimodel_ss not provided
            epochs = 100
            batch_size = 32
            cnn_filters = [32, 64]
            n_cnn_layers = 2
            lstm_units = 128
            n_lstm_layers = 2
            dropout_rate = 0.3
            learning_rate = 0.001
        else:
            epochs = aimodel_ss.cnn_lstm_epochs
            batch_size = aimodel_ss.cnn_lstm_batch_size
            cnn_filters = aimodel_ss.cnn_lstm_cnn_filters
            n_cnn_layers = aimodel_ss.cnn_lstm_n_cnn_layers
            lstm_units = aimodel_ss.cnn_lstm_lstm_units
            n_lstm_layers = aimodel_ss.cnn_lstm_n_lstm_layers
            dropout_rate = aimodel_ss.cnn_lstm_dropout_rate
            learning_rate = aimodel_ss.cnn_lstm_learning_rate
        
        use_mixed_precision = bool(aimodel_ss.mixed_precision) if aimodel_ss else False

        # Use autoregressive_n from config as sequence_length if provided
        # Otherwise fall back to None (will infer from input)
        sequence_length = autoregressive_n if autoregressive_n is not None else None

        return CNNLSTMClassifierWrapper(
            sequence_length=sequence_length,  # Use autoregressive_n from config
            epochs=epochs,
            batch_size=batch_size,
            verbose=1,  # Always verbose=1 to show training progress (can be overridden in keras_wrapper if needed)
            random_state=seed,
            cnn_filters=cnn_filters,
            n_cnn_layers=n_cnn_layers,
            lstm_units=lstm_units,
            n_lstm_layers=n_lstm_layers,
            dropout_rate=dropout_rate,
            learning_rate=learning_rate,
            use_mixed_precision=use_mixed_precision
        )

    # unidentified
    return None
