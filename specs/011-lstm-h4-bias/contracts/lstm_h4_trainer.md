# Contract: H4BiasTrainer

**File**: `src/ml/lstm_h4_trainer.py`  
**Purpose**: Build training dataset from H4 OHLCV CSV and train LSTM model

---

## Public API

```python
class H4BiasTrainer:

    def __init__(self, config: dict) -> None:
        """Read training hyperparams from config['analysis']['h4_bias']."""

    def train(self, csv_path: str | Path, output_dir: str | Path) -> TrainResult:
        """End-to-end training pipeline.
        
        Steps:
          1. Load XAUUSD_H4.csv → pd.DataFrame
          2. Validate row count ≥ 100 (FR-009)
          3. LSTMLabeler.label(df) → label column
          4. FeatureBuilder.build(df) → (n, 7) feature matrix
          5. create_sequences(features, labels) → (N, 64, 7) + label array
          6. train_test_split(80/20, stratified)
          7. build_model() → compiled Keras Sequential
          8. model.fit(X_train, y_train, epochs=50, batch_size=32, validation_data=...)
          9. evaluate(X_val, y_val) → per-class metrics
          10. model.save(output_dir / 'lstm_h4_bias.keras')
          11. json.dump(columns_manifest, output_dir / 'lstm_h4_bias_columns.json')
          12. return TrainResult
        
        Raises ValueError when < 100 bars.
        Logs training progress at INFO (epoch summaries).
        """


class LSTMLabeler:

    @staticmethod
    def label(df: pd.DataFrame, horizon: int = 4, atr_multiplier: float = 0.5) -> pd.Series:
        """Assign BULLISH/BEARISH/NEUTRAL label to each H4 bar.
        
        Label at index t uses close[t+horizon] vs close[t].
        Last `horizon` rows receive NaN (cannot be labeled); trainer drops them.
        Returns pd.Series of int: 0=BULLISH, 1=BEARISH, 2=NEUTRAL
        """


class FeatureBuilder:

    @staticmethod
    def build(df: pd.DataFrame) -> np.ndarray:
        """Compute 7 per-bar features from OHLCV DataFrame.
        
        Input columns required: open, high, low, close, volume (or tick_volume).
        Returns np.ndarray of shape (n_bars, 7).
        First row may have NaN for difference-based features — trainer drops it.
        """
```

---

## Training Hyperparameters (from config or defaults)

| Parameter | Config Key | Default |
|-----------|-----------|---------|
| Lookback window | `lstm_lookback_bars` | 64 |
| Label horizon | `lstm_label_horizon` | 4 |
| ATR multiplier | `lstm_label_atr_multiplier` | 0.5 |
| Epochs | (fixed) | 50 |
| Batch size | (fixed) | 32 |
| LSTM units layer 1 | (fixed) | 64 |
| LSTM units layer 2 | (fixed) | 32 |
| Dropout | (fixed) | 0.2 |

---

## CLI Entry Point

```bash
python -m src.ml.lstm_h4_trainer \
    --dataset data/historical/XAUUSD_H4.csv \
    --out backtest/models
```

Prints `TrainResult` summary on completion:
```
Training complete:
  val_accuracy      : 0.583
  bullish_precision : 0.61
  bearish_precision : 0.59
  neutral_precision : 0.52
  n_training_samples: 4252
  model_path        : backtest/models/lstm_h4_bias.keras
```
