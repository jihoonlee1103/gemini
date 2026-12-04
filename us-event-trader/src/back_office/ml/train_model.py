"""누적된 SQLite 이벤트 + 실제 주가 반응 데이터로 자체 매매 AI 모델(LightGBM)을 학습하는 스크립트."""

from pathlib import Path
import pickle
import sqlite3

from config.settings import PROJECT_ROOT, Settings

EVENT_TYPES = ("earnings", "fda", "contract", "mna", "offering", "lawsuit", "macro", "other")
MODEL_PATH = PROJECT_ROOT / "models" / "event_win_classifier.pkl"


def load_training_rows(db_path: Path) -> list[dict]:
    if not db_path.exists():
        return []
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT
                a.event_type,
                a.sentiment,
                a.impact_score,
                a.confidence,
                e.source,
                o.ret_1h,
                o.ret_1d,
                o.label_up
            FROM analyses a
            JOIN events e ON e.dedup_key = a.event_dedup_key
            JOIN event_outcomes o ON o.event_dedup_key = a.event_dedup_key
            WHERE o.label_up IS NOT NULL
            """
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def encode_features(rows: list[dict]) -> tuple[list[list[float]], list[int]]:
    features: list[list[float]] = []
    labels: list[int] = []

    for r in rows:
        ev_type = str(r.get("event_type", "other")).lower()
        type_vec = [1.0 if ev_type == t else 0.0 for t in EVENT_TYPES]
        is_sec = 1.0 if r.get("source") == "sec_edgar" else 0.0
        vec = [
            float(r.get("sentiment", 0.0)),
            float(r.get("impact_score", 1)),
            float(r.get("confidence", 0.5)),
            is_sec,
            *type_vec,
        ]
        features.append(vec)
        labels.append(int(r["label_up"]))

    return features, labels


def train_and_save(db_path: Path, model_path: Path = MODEL_PATH) -> None:
    rows = load_training_rows(db_path)
    if len(rows) < 50:
        print(
            f"[안내] 학습에 필요한 라벨링 데이터가 아직 부족합니다. "
            f"(현재 {len(rows)}건 / 최소 권장 50건 이상)\n"
            f"1개월 모의투자 모니터링으로 event_outcomes 데이터를 쌓은 뒤 다시 실행하세요."
        )
        return

    X, y = encode_features(rows)

    try:
        from lightgbm import LGBMClassifier
        from sklearn.model_selection import train_test_split
        from sklearn.metrics import accuracy_score
    except ImportError as exc:
        raise RuntimeError(
            "자체 모델 학습에는 'pip install lightgbm scikit-learn' 설치가 필요합니다."
        ) from exc

    X_train, X_val, y_train, y_val = train_test_split(
        X, y, test_size=0.2, random_state=42, stratify=y if len(set(y)) > 1 else None
    )

    clf = LGBMClassifier(
        n_estimators=200,
        learning_rate=0.05,
        num_leaves=15,
        random_state=42,
    )
    clf.fit(X_train, y_train)
    val_preds = clf.predict(X_val)
    acc = accuracy_score(y_val, val_preds)

    model_path.parent.mkdir(parents=True, exist_ok=True)
    with model_path.open("wb") as f:
        pickle.dump({"model": clf, "event_types": EVENT_TYPES}, f)

    print(f"[학습 완료] 검증 정확도: {acc:.2%} | 저장 경로: {model_path}")


def main() -> None:
    settings = Settings.load()
    train_and_save(settings.db_path)


if __name__ == "__main__":
    main()
