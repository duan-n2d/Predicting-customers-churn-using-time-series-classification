"""Audit a proposed time-series split manifest; not the paper's training code."""
import argparse
import csv
import json
import sys
from collections import Counter
from datetime import date

FIELDS = ("customer_id", "split", "feature_start", "feature_end_exclusive",
          "prediction_at", "label_end_exclusive", "label_available_at")
DATE_FIELDS = FIELDS[2:]


def day(value):
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("expected YYYY-MM-DD")
    return parsed


def audit(stream, evaluation_as_of):
    """All boundaries use dates; same-day label availability is conservatively excluded."""
    reader = csv.DictReader(stream, strict=True)
    counts, errors = Counter(), Counter()
    examples = []
    seen = set()
    first_test = None
    latest_train_label = None

    def error(code, line):
        errors[code] += 1
        if len(examples) < 10:
            examples.append({"line": line, "code": code})

    if reader.fieldnames != list(FIELDS):
        error("invalid_header", 1)
    else:
        for row in reader:
            line = reader.line_num
            if None in row or any(v is None or not v.strip() for v in row.values()):
                error("invalid_row", line)
                continue
            split = row["split"]
            if split not in ("train", "test"):
                error("invalid_split", line)
                continue
            try:
                start, end, pred, label_end, available = (day(row[f]) for f in DATE_FIELDS)
            except ValueError:
                error("invalid_date", line)
                continue
            counts[split] += 1
            identity = (row["customer_id"].strip(), pred)
            if identity in seen:
                error("duplicate_customer_prediction", line)
            seen.add(identity)
            if not start < end <= pred < label_end <= available:
                error("invalid_temporal_order", line)
            if available >= evaluation_as_of:
                error("label_not_available_at_evaluation", line)
            if split == "train":
                latest_train_label = max(latest_train_label or available, available)
            else:
                first_test = min(first_test or pred, pred)
        if not counts["train"] or not counts["test"]:
            error("missing_train_or_test", None)
        if latest_train_label is not None and first_test is not None:
            if latest_train_label >= first_test:
                error("train_label_not_known_before_test", None)

    return {
        "passed": not errors, "train_rows": counts["train"], "test_rows": counts["test"],
        "evaluation_as_of": evaluation_as_of.isoformat(),
        "first_test_prediction": first_test.isoformat() if first_test else None,
        "latest_train_label_available": latest_train_label.isoformat() if latest_train_label else None,
        "errors": dict(errors), "examples": examples,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", help="CSV with exact schema described in README")
    parser.add_argument("--evaluation-as-of", required=True, type=day)
    args = parser.parse_args(argv)
    try:
        with open(args.manifest, encoding="utf-8-sig", newline="") as f:
            result = audit(f, args.evaluation_as_of)
    except (OSError, UnicodeError, csv.Error):
        print(json.dumps({"passed": False, "errors": {"unreadable_manifest": 1}}))
        return 2
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
