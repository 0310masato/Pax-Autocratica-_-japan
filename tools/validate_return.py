from __future__ import annotations

import argparse
import csv
import json
import re
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

try:
    from validate_packet import (
        IMMUTABLE_WORKPACK_FIELDS,
        WORKPACK_FIELDS,
        Issues,
        read_csv,
        sha256_file,
        sha256_text,
        signature_parts,
        signatures,
        write_report,
    )
except ImportError:  # pragma: no cover - supports package-style execution
    from .validate_packet import (
        IMMUTABLE_WORKPACK_FIELDS,
        WORKPACK_FIELDS,
        Issues,
        read_csv,
        sha256_file,
        sha256_text,
        signature_parts,
        signatures,
        write_report,
    )


VALIDATOR_VERSION = "1.0"
FINAL_STATUSES = {"translated", "needs_context", "intentional_unchanged"}
LITERAL_NEWLINE_RE = re.compile(r"\\r\\n|\\r|\\n")


def _duplicates(values: Iterable[str]) -> list[str]:
    counts = Counter(values)
    return sorted(value for value, count in counts.items() if count > 1)


def _add_mismatch(
    issues: Issues,
    *,
    code: str,
    message: str,
    unit_id: str,
    field: str,
    expected: Any,
    actual: Any,
) -> None:
    if actual != expected:
        issues.add(
            code,
            message,
            unit_id=unit_id,
            field=field,
            expected=expected,
            actual=actual,
        )


def validate_translation_structure(
    english: str,
    japanese: str,
    unit_id: str,
    issues: Issues,
) -> None:
    english_parts = signature_parts(english)
    japanese_parts = signature_parts(japanese)
    checks = [
        (
            "placeholder_mismatch",
            "placeholder",
            "Placeholder spelling, count, and order must exactly match English",
            english_parts["placeholders"],
            japanese_parts["placeholders"],
        ),
        (
            "tag_mismatch",
            "tag",
            "Rich-text tag spelling, attributes, count, and order must exactly match English",
            english_parts["tags"],
            japanese_parts["tags"],
        ),
        (
            "url_mismatch",
            "url",
            "URL spelling, count, and order must exactly match English",
            english_parts["urls"],
            japanese_parts["urls"],
        ),
        (
            "physical_newline_mismatch",
            "physical_newlines",
            "Physical CRLF/CR/LF type, count, and order must exactly match English",
            english_parts["physical_newlines"],
            japanese_parts["physical_newlines"],
        ),
        (
            "literal_newline_mismatch",
            "literal_newlines",
            r"Literal \r\n/\r/\n sequence must exactly match English",
            LITERAL_NEWLINE_RE.findall(english),
            LITERAL_NEWLINE_RE.findall(japanese),
        ),
        (
            "leading_whitespace_mismatch",
            "leading_whitespace",
            "Leading whitespace must exactly match English",
            english_parts["leading"],
            japanese_parts["leading"],
        ),
        (
            "trailing_whitespace_mismatch",
            "trailing_whitespace",
            "Trailing whitespace must exactly match English",
            english_parts["trailing"],
            japanese_parts["trailing"],
        ),
        (
            "tab_count_mismatch",
            "tabs",
            "Tab count must exactly match English",
            english_parts["tabs"],
            japanese_parts["tabs"],
        ),
    ]
    for code, field, message, expected, actual in checks:
        _add_mismatch(
            issues,
            code=code,
            message=message,
            unit_id=unit_id,
            field=field,
            expected=expected,
            actual=actual,
        )


def validate_baseline_row(
    row: dict[str, str], row_number: int, baseline_path: Path, issues: Issues
) -> None:
    unit_id = row["unit_id"]
    english = row["english"]
    english_hash = sha256_text(english)
    if not english.strip():
        issues.add(
            "baseline_empty_english",
            "Baseline English must be meaningful",
            location=f"{baseline_path}:{row_number}",
            unit_id=unit_id,
        )
    _add_mismatch(
        issues,
        code="baseline_english_hash_mismatch",
        message="Baseline english_sha256 does not match English text",
        unit_id=unit_id,
        field="english_sha256",
        expected=english_hash,
        actual=row["english_sha256"],
    )
    _add_mismatch(
        issues,
        code="baseline_unit_id_mismatch",
        message="Baseline unit_id is not derived from English SHA-256",
        unit_id=unit_id,
        field="unit_id",
        expected=f"u-{english_hash}",
        actual=unit_id,
    )
    for field, expected in signatures(english).items():
        _add_mismatch(
            issues,
            code="baseline_signature_mismatch",
            message=f"Baseline {field} does not match English text",
            unit_id=unit_id,
            field=field,
            expected=expected,
            actual=row[field],
        )
    if row["japanese_translation"] != "":
        issues.add(
            "baseline_translation_not_empty",
            "Baseline workpack Japanese translation must be empty",
            unit_id=unit_id,
            actual=row["japanese_translation"],
        )
    if row["translation_status"] != "untranslated":
        issues.add(
            "baseline_status_mismatch",
            "Baseline workpack status must be untranslated",
            unit_id=unit_id,
            actual=row["translation_status"],
        )
    if row["translator_notes"] != "":
        issues.add(
            "baseline_notes_not_empty",
            "Baseline workpack translator_notes must be empty",
            unit_id=unit_id,
            actual=row["translator_notes"],
        )


def validate_status(
    row: dict[str, str],
    baseline: dict[str, str] | None,
    allow_untranslated: bool,
    issues: Issues,
) -> None:
    unit_id = row["unit_id"]
    status = row["translation_status"]
    japanese = row["japanese_translation"]
    notes = row["translator_notes"]
    allowed = set(FINAL_STATUSES)
    if allow_untranslated:
        allowed.add("untranslated")
    if status not in allowed:
        issues.add(
            "invalid_translation_status",
            "Return row has a disallowed translation_status",
            unit_id=unit_id,
            expected=sorted(allowed),
            actual=status,
        )
        return

    english = baseline["english"] if baseline is not None else None
    if status == "translated":
        if not japanese.strip():
            issues.add(
                "translated_text_missing",
                "translated status requires non-whitespace Japanese text",
                unit_id=unit_id,
            )
        elif english is not None and japanese == english:
            issues.add(
                "translated_text_unchanged",
                "Text identical to English must use intentional_unchanged",
                unit_id=unit_id,
            )
    elif status == "needs_context":
        if japanese != "":
            issues.add(
                "needs_context_translation_not_empty",
                "needs_context requires an exactly empty Japanese translation",
                unit_id=unit_id,
                actual=japanese,
            )
        if not notes.strip():
            issues.add(
                "needs_context_note_missing",
                "needs_context requires translator_notes describing missing context",
                unit_id=unit_id,
            )
    elif status == "intentional_unchanged":
        if english is not None and japanese != english:
            issues.add(
                "intentional_unchanged_text_mismatch",
                "intentional_unchanged requires Japanese text to exactly equal English",
                unit_id=unit_id,
                expected=english,
                actual=japanese,
            )
        if not notes.strip():
            issues.add(
                "intentional_unchanged_note_missing",
                "intentional_unchanged requires a reason in translator_notes",
                unit_id=unit_id,
            )
    elif status == "untranslated" and japanese != "":
        issues.add(
            "untranslated_text_not_empty",
            "Allowed untranslated rows must have an exactly empty Japanese translation",
            unit_id=unit_id,
            actual=japanese,
        )

    if english is not None and japanese != "":
        validate_translation_structure(english, japanese, unit_id, issues)


def validate_return(
    *,
    baseline_path: Path,
    return_path: Path,
    assignment_id: str,
    owner: str,
    allow_untranslated: bool = False,
) -> dict[str, Any]:
    issues = Issues()
    _, baseline_rows = read_csv(
        baseline_path, WORKPACK_FIELDS, issues, "baseline workpack"
    )
    _, return_rows = read_csv(return_path, WORKPACK_FIELDS, issues, "return workpack")

    baseline_duplicates = _duplicates(row["unit_id"] for row in baseline_rows)
    return_duplicates = _duplicates(row["unit_id"] for row in return_rows)
    for unit_id in baseline_duplicates:
        issues.add(
            "duplicate_baseline_unit",
            "Baseline workpack repeats a unit_id",
            unit_id=unit_id,
        )
    for unit_id in return_duplicates:
        issues.add(
            "duplicate_return_unit",
            "Return workpack repeats a unit_id",
            unit_id=unit_id,
        )

    for row_number, row in enumerate(baseline_rows, start=2):
        validate_baseline_row(row, row_number, baseline_path, issues)

    baseline_assignment_ids = {row["assignment_id"] for row in baseline_rows}
    baseline_owners = {row["owner"] for row in baseline_rows}
    if len(baseline_assignment_ids) != 1 or "" in baseline_assignment_ids:
        issues.add(
            "baseline_assignment_not_unique",
            "Baseline workpack must contain exactly one non-empty assignment_id",
            actual=sorted(baseline_assignment_ids),
        )
    if len(baseline_owners) != 1 or "" in baseline_owners:
        issues.add(
            "baseline_owner_not_unique",
            "Baseline workpack must contain exactly one non-empty owner",
            actual=sorted(baseline_owners),
        )
    if baseline_assignment_ids != {assignment_id}:
        issues.add(
            "baseline_assignment_mismatch",
            "Baseline assignment_id differs from the expected assignment",
            expected=assignment_id,
            actual=sorted(baseline_assignment_ids),
        )
    if baseline_owners != {owner}:
        issues.add(
            "baseline_owner_mismatch",
            "Baseline owner differs from the expected owner",
            expected=owner,
            actual=sorted(baseline_owners),
        )

    return_assignment_ids = {row["assignment_id"] for row in return_rows}
    return_owners = {row["owner"] for row in return_rows}
    if return_assignment_ids != {assignment_id}:
        issues.add(
            "return_assignment_mismatch",
            "Return assignment_id differs from the expected assignment",
            expected=assignment_id,
            actual=sorted(return_assignment_ids),
        )
    if return_owners != {owner}:
        issues.add(
            "return_owner_mismatch",
            "Return owner differs from the expected owner",
            expected=owner,
            actual=sorted(return_owners),
        )

    baseline_ids = [row["unit_id"] for row in baseline_rows]
    return_ids = [row["unit_id"] for row in return_rows]
    baseline_set = set(baseline_ids)
    return_set = set(return_ids)
    if baseline_set != return_set:
        issues.add(
            "return_unit_set_mismatch",
            "Return must contain exactly the baseline unit set",
            expected={"missing_from_return": sorted(baseline_set - return_set)},
            actual={"unexpected_in_return": sorted(return_set - baseline_set)},
        )
    if len(baseline_rows) != len(return_rows):
        issues.add(
            "return_row_count_mismatch",
            "Return row count must exactly equal baseline row count",
            expected=len(baseline_rows),
            actual=len(return_rows),
        )
    if baseline_ids != return_ids:
        issues.add(
            "return_row_order_mismatch",
            "Return unit row order must exactly match the baseline",
        )

    baseline_by_id: dict[str, dict[str, str]] = {}
    for row in baseline_rows:
        baseline_by_id.setdefault(row["unit_id"], row)

    for row in return_rows:
        unit_id = row["unit_id"]
        baseline = baseline_by_id.get(unit_id)
        if baseline is not None:
            for field in IMMUTABLE_WORKPACK_FIELDS:
                if row[field] != baseline[field]:
                    issues.add(
                        "immutable_field_changed",
                        "Return changed an immutable workpack field",
                        unit_id=unit_id,
                        field=field,
                        expected=baseline[field],
                        actual=row[field],
                    )
        validate_status(row, baseline, allow_untranslated, issues)

    status_counts = Counter(row["translation_status"] for row in return_rows)
    try:
        baseline_hash = sha256_file(baseline_path)
    except OSError as exc:
        baseline_hash = None
        issues.add(
            "file_hash_error",
            f"Could not hash baseline workpack: {exc}",
            location=str(baseline_path),
        )
    try:
        return_hash = sha256_file(return_path)
    except OSError as exc:
        return_hash = None
        issues.add(
            "file_hash_error",
            f"Could not hash return workpack: {exc}",
            location=str(return_path),
        )

    return {
        "validator": "validate_return",
        "validator_version": VALIDATOR_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "valid": not issues.items,
        "allow_untranslated": allow_untranslated,
        "assignment_id": assignment_id,
        "owner": owner,
        "inputs": {
            "baseline": {
                "path": str(baseline_path.resolve()),
                "sha256": baseline_hash,
            },
            "return": {"path": str(return_path.resolve()), "sha256": return_hash},
        },
        "counts": {
            "baseline_rows": len(baseline_rows),
            "return_rows": len(return_rows),
            "statuses": dict(sorted(status_counts.items())),
            "errors": len(issues.items),
        },
        "errors": issues.items,
    }


def _write_csv(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=WORKPACK_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _make_baseline_row(index: int, english: str) -> dict[str, str]:
    english_hash = sha256_text(english)
    return {
        "assignment_id": "selftest-a001",
        "unit_id": f"u-{english_hash}",
        "owner": "selftest-owner",
        "priority": "P0",
        "category_hint": "UI",
        "key_count": "1",
        "key_sample": f"UI/SelfTest{index}",
        "english": english,
        "english_sha256": english_hash,
        **signatures(english),
        "japanese_translation": "",
        "translation_status": "untranslated",
        "translator_notes": "",
    }


def run_self_test() -> dict[str, Any]:
    cases: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="validate-return-") as temp:
        root = Path(temp)
        baseline_path = root / "baseline.csv"
        return_path = root / "return.csv"
        english_structured = "\tOpen <b>{0}</b>\nhttps://example.com/x \\n "
        baseline_rows = [
            _make_baseline_row(1, english_structured),
            _make_baseline_row(2, "Charge"),
            _make_baseline_row(3, "PAX"),
        ]
        _write_csv(baseline_path, baseline_rows)

        valid_rows = [dict(row) for row in baseline_rows]
        valid_rows[0].update(
            {
                "japanese_translation": "\t開く <b>{0}</b>\nhttps://example.com/x \\n ",
                "translation_status": "translated",
            }
        )
        valid_rows[1].update(
            {
                "translation_status": "needs_context",
                "translator_notes": "The action lacks context.",
            }
        )
        valid_rows[2].update(
            {
                "japanese_translation": "PAX",
                "translation_status": "intentional_unchanged",
                "translator_notes": "Proper name.",
            }
        )
        _write_csv(return_path, valid_rows)
        valid_report = validate_return(
            baseline_path=baseline_path,
            return_path=return_path,
            assignment_id="selftest-a001",
            owner="selftest-owner",
        )
        cases.append({"name": "valid_return", "passed": valid_report["valid"]})

        wrong_identity_report = validate_return(
            baseline_path=baseline_path,
            return_path=return_path,
            assignment_id="wrong-a001",
            owner="wrong-owner",
        )
        wrong_identity_codes = {
            item["code"] for item in wrong_identity_report["errors"]
        }
        cases.append(
            {
                "name": "wrong_assignment_and_owner_rejected",
                "passed": (
                    not wrong_identity_report["valid"]
                    and "baseline_assignment_mismatch" in wrong_identity_codes
                    and "baseline_owner_mismatch" in wrong_identity_codes
                    and "return_assignment_mismatch" in wrong_identity_codes
                    and "return_owner_mismatch" in wrong_identity_codes
                ),
            }
        )

        tampered_rows = [dict(row) for row in valid_rows]
        tampered_rows[0]["priority"] = "P2"
        tampered_rows[0]["japanese_translation"] = (
            "\t開く <b></b>\nhttps://example.com/x "
        )
        _write_csv(return_path, tampered_rows)
        tampered_report = validate_return(
            baseline_path=baseline_path,
            return_path=return_path,
            assignment_id="selftest-a001",
            owner="selftest-owner",
        )
        tampered_codes = {item["code"] for item in tampered_report["errors"]}
        cases.append(
            {
                "name": "immutable_and_placeholder_tamper_rejected",
                "passed": (
                    not tampered_report["valid"]
                    and "immutable_field_changed" in tampered_codes
                    and "placeholder_mismatch" in tampered_codes
                ),
            }
        )

        structure_rows = [dict(row) for row in valid_rows]
        structure_rows[0]["japanese_translation"] = (
            "開く <i>{1}</i>\r\nhttps://example.org/y"
        )
        _write_csv(return_path, structure_rows)
        structure_report = validate_return(
            baseline_path=baseline_path,
            return_path=return_path,
            assignment_id="selftest-a001",
            owner="selftest-owner",
        )
        structure_codes = {item["code"] for item in structure_report["errors"]}
        required_structure_codes = {
            "placeholder_mismatch",
            "tag_mismatch",
            "url_mismatch",
            "physical_newline_mismatch",
            "literal_newline_mismatch",
            "leading_whitespace_mismatch",
            "trailing_whitespace_mismatch",
            "tab_count_mismatch",
        }
        cases.append(
            {
                "name": "all_structural_mismatches_rejected",
                "passed": (
                    not structure_report["valid"]
                    and required_structure_codes <= structure_codes
                ),
            }
        )

        partial_rows = [dict(row) for row in valid_rows]
        partial_rows[1].update(
            {
                "japanese_translation": "",
                "translation_status": "untranslated",
                "translator_notes": "",
            }
        )
        _write_csv(return_path, partial_rows)
        default_report = validate_return(
            baseline_path=baseline_path,
            return_path=return_path,
            assignment_id="selftest-a001",
            owner="selftest-owner",
        )
        allowed_report = validate_return(
            baseline_path=baseline_path,
            return_path=return_path,
            assignment_id="selftest-a001",
            owner="selftest-owner",
            allow_untranslated=True,
        )
        cases.append(
            {
                "name": "untranslated_requires_opt_in",
                "passed": not default_report["valid"] and allowed_report["valid"],
            }
        )

    return {
        "validator": "validate_return",
        "self_test": "pass" if all(case["passed"] for case in cases) else "fail",
        "cases": cases,
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Validate a returned Pax Autocratica translation workpack against its "
            "immutable baseline. Only the explicitly supplied CSV files are read."
        )
    )
    parser.add_argument(
        "--baseline",
        "--baseline-workpack",
        "--workpack",
        dest="baseline",
        type=Path,
        help="Original issued workpack CSV",
    )
    parser.add_argument(
        "--return",
        "--return-csv",
        dest="return_path",
        type=Path,
        help="Returned translation workpack CSV",
    )
    parser.add_argument("--assignment-id", help="Expected assignment_id")
    parser.add_argument("--owner", help="Expected owner")
    parser.add_argument(
        "--allow-untranslated",
        action="store_true",
        help="Allow untranslated rows for an explicitly partial return",
    )
    parser.add_argument("--report", type=Path, help="Optional JSON report output")
    parser.add_argument("--self-test", action="store_true", help="Run isolated built-in tests")
    args = parser.parse_args(argv)
    if not args.self_test:
        missing = [
            option
            for option, value in (
                ("--baseline", args.baseline),
                ("--return-csv", args.return_path),
                ("--assignment-id", args.assignment_id),
                ("--owner", args.owner),
            )
            if value is None
        ]
        if missing:
            parser.error("required unless --self-test: " + ", ".join(missing))
    return args


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.self_test:
        result = run_self_test()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["self_test"] == "pass" else 1
    report = validate_return(
        baseline_path=args.baseline,
        return_path=args.return_path,
        assignment_id=args.assignment_id,
        owner=args.owner,
        allow_untranslated=args.allow_untranslated,
    )
    if args.report:
        report_path = args.report.resolve()
        if report_path in {args.baseline.resolve(), args.return_path.resolve()}:
            raise SystemExit("--report must not overwrite a CSV input")
        write_report(args.report, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
