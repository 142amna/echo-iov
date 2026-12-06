
"""Classification metrics for ECHO-IoV evaluation."""

LABELS = ("malicious_consistent", "benign", "inconclusive")


def classification_metrics(y_true, y_pred):
    if len(y_true) != len(y_pred):
        raise ValueError("True and predicted labels must have equal lengths.")

    if not y_true:
        raise ValueError("Cannot evaluate an empty dataset.")

    for label in list(y_true) + list(y_pred):
        if label not in LABELS:
            raise ValueError(f"Unknown diagnosis label: {label}")

    confusion = {
        actual: {predicted: 0 for predicted in LABELS}
        for actual in LABELS
    }

    for actual, predicted in zip(y_true, y_pred):
        confusion[actual][predicted] += 1

    per_class = {}

    for label in LABELS:
        tp = confusion[label][label]
        fp = sum(confusion[other][label] for other in LABELS if other != label)
        fn = sum(confusion[label][other] for other in LABELS if other != label)

        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = (
            2 * precision * recall / (precision + recall)
            if precision + recall else 0.0
        )

        per_class[label] = {
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "support": tp + fn,
        }

    accuracy = sum(confusion[label][label] for label in LABELS) / len(y_true)
    macro_f1 = sum(per_class[label]["f1"] for label in LABELS) / len(LABELS)

    benign_total = sum(confusion["benign"].values())
    false_accusations = confusion["benign"]["malicious_consistent"]

    decided_indices = [
        i for i, label in enumerate(y_pred)
        if label != "inconclusive"
    ]
    decided_correct = sum(
        y_true[i] == y_pred[i] for i in decided_indices
    )

    return {
        "accuracy": accuracy,
        "macro_f1": macro_f1,
        "per_class": per_class,
        "confusion_matrix": confusion,
        "false_accusations": false_accusations,
        "benign_total": benign_total,
        "false_accusation_rate": (
            false_accusations / benign_total if benign_total else None
        ),
        "coverage": len(decided_indices) / len(y_true),
        "inconclusive_rate": 1 - len(decided_indices) / len(y_true),
        "decided_case_accuracy": (
            decided_correct / len(decided_indices)
            if decided_indices else None
        ),
    }

