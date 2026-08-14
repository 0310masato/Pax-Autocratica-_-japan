from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence


VALIDATOR_VERSION = "1.0"
CONTRACT_VERSION = "PA-LOC-2PC-v2"
STEAM_APP_ID = "1067360"
STEAM_BUILD_ID = "24690937"
ORIGINAL_DATA_SHA256 = (
    "c1a121365d176935129f2b81996128de0f1afd4f5cde387b161ba43118ad6ea2"
)
ORIGINAL_DATA_BYTES = 506_356_251
ORIGINAL_FONT_SHA256 = (
    "4c4e8bbd9502749600b4bc504503cab7dd15cf87bf46ca137e12ddbc8fba190c"
)
ORIGINAL_FONT_BYTES = 53_023_641
SOURCE_SNAPSHOT_SHA256 = (
    "a7adcecc1e25ce4a49f9cde8386d8fd7644c9432f5af806c6370d64d1093f768"
)

ASSIGNMENT_FIELDS = [
    "assignment_id",
    "unit_id",
    "owner",
    "assignment_status",
    "issued_at",
    "source_snapshot_sha256",
]

# Keep this in the same order as build_collaboration_files.py:WORKPACK_FIELDS.
WORKPACK_FIELDS = [
    "assignment_id",
    "unit_id",
    "owner",
    "priority",
    "category_hint",
    "key_count",
    "key_sample",
    "english",
    "english_sha256",
    "placeholder_signature",
    "tag_signature",
    "url_signature",
    "newline_signature",
    "whitespace_signature",
    "japanese_translation",
    "translation_status",
    "translator_notes",
]
IMMUTABLE_WORKPACK_FIELDS = WORKPACK_FIELDS[:14]
MUTABLE_WORKPACK_FIELDS = WORKPACK_FIELDS[14:]

SNAPSHOT_FIELDS = {
    "contract_version",
    "steam_app_id",
    "steam_build_id",
    "language_policy",
    "original_data",
    "original_font_bundle",
    "audit_csv",
    "seed_csv_sha256",
    "term_count",
    "english_source_eligible_key_count",
    "blocked_no_meaningful_english_key_count",
    "blocked_non_english_source_key_count",
    "translation_unit_count",
    "source_snapshot_sha256",
    "created_at",
}
MANIFEST_FIELDS = {
    "contract_version",
    "created_at",
    "source_snapshot_sha256",
    "policy",
    "mutable_workpack_columns",
    "counts",
    "files",
}

PLACEHOLDER_RE = re.compile(
    r"\$\{[^{}\r\n]+\}"
    r"|\{[^{}\r\n]+\}"
    r"|(?<!\d)%(?:\d+\$)?[-+#0']*(?:\d+|\*)?(?:\.\d+|\.\*)?"
    r"[hlLzjt]*[diuoxXfFeEgGaAcspn]"
)
TAG_RE = re.compile(r"</?[A-Za-z][^<>\r\n]*>")
URL_RE = re.compile(r"https?://[^\s<>\"']+")
NEWLINE_RE = re.compile(r"\r\n|\r|\n")
LEADING_WS_RE = re.compile(r"^\s*")
TRAILING_WS_RE = re.compile(r"\s*$")
SHA256_RE = re.compile(r"[0-9a-f]{64}")


class DuplicateJsonKeyError(ValueError):
    pass


class Issues:
    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []

    def add(
        self,
        code: str,
        message: str,
        *,
        location: str | None = None,
        unit_id: str | None = None,
        field: str | None = None,
        expected: Any = None,
        actual: Any = None,
    ) -> None:
        item: dict[str, Any] = {"code": code, "message": message}
        if location:
            item["location"] = location
        if unit_id:
            item["unit_id"] = unit_id
        if field:
            item["field"] = field
        if expected is not None:
            item["expected"] = _bounded(expected)
        if actual is not None:
            item["actual"] = _bounded(actual)
        self.items.append(item)


def _bounded(value: Any, limit: int = 240) -> Any:
    if isinstance(value, str) and len(value) > limit:
        return value[:limit] + f"... <{len(value) - limit} more chars>"
    return value


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def json_compact(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def canonical_json_hash(value: Any) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def signature_parts(value: str) -> dict[str, Any]:
    newline_kinds = [
        "CRLF" if token == "\r\n" else "CR" if token == "\r" else "LF"
        for token in NEWLINE_RE.findall(value)
    ]
    return {
        "placeholders": PLACEHOLDER_RE.findall(value),
        "tags": TAG_RE.findall(value),
        "urls": URL_RE.findall(value),
        "physical_newlines": newline_kinds,
        "literal_backslash_n": value.count(r"\n"),
        "leading": LEADING_WS_RE.match(value).group(0),
        "trailing": TRAILING_WS_RE.search(value).group(0),
        "tabs": value.count("\t"),
    }


def signatures(value: str) -> dict[str, str]:
    parts = signature_parts(value)
    return {
        "placeholder_signature": json_compact(parts["placeholders"]),
        "tag_signature": json_compact(parts["tags"]),
        "url_signature": json_compact(parts["urls"]),
        "newline_signature": json_compact(
            {
                "physical": parts["physical_newlines"],
                "literal_backslash_n": parts["literal_backslash_n"],
            }
        ),
        "whitespace_signature": json_compact(
            {
                "leading": parts["leading"],
                "trailing": parts["trailing"],
                "tabs": parts["tabs"],
            }
        ),
    }


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateJsonKeyError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def read_json(path: Path, issues: Issues, label: str) -> dict[str, Any] | None:
    try:
        with path.open("r", encoding="utf-8") as handle:
            value = json.load(handle, object_pairs_hook=_unique_json_object)
    except (OSError, UnicodeError, json.JSONDecodeError, DuplicateJsonKeyError) as exc:
        issues.add("json_read_error", f"Could not read {label}: {exc}", location=str(path))
        return None
    if not isinstance(value, dict):
        issues.add("json_root_not_object", f"{label} root must be an object", location=str(path))
        return None
    return value


def read_csv(
    path: Path,
    expected_fields: Sequence[str],
    issues: Issues,
    label: str,
) -> tuple[list[str], list[dict[str, str]]]:
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle, strict=True)
            raw_header = list(reader.fieldnames or [])
            if raw_header != list(expected_fields):
                issues.add(
                    "csv_header_mismatch",
                    f"{label} header does not exactly match the contract",
                    location=str(path),
                    expected=list(expected_fields),
                    actual=raw_header,
                )
            for field in raw_header:
                if "chinese" in field.casefold():
                    issues.add(
                        "forbidden_chinese_column",
                        f"{label} contains a forbidden Chinese column",
                        location=str(path),
                        field=field,
                    )
            rows: list[dict[str, str]] = []
            for row_number, raw in enumerate(reader, start=2):
                if None in raw:
                    issues.add(
                        "csv_extra_values",
                        f"{label} row has values beyond its header",
                        location=f"{path}:{row_number}",
                    )
                missing_values = [
                    field for field in expected_fields if raw.get(field) is None
                ]
                if missing_values:
                    issues.add(
                        "csv_missing_values",
                        f"{label} row has fewer values than the header",
                        location=f"{path}:{row_number}",
                        actual=missing_values,
                    )
                normalized: dict[str, str] = {}
                for field in expected_fields:
                    value = raw.get(field, "")
                    normalized[field] = "" if value is None else value
                rows.append(normalized)
    except (OSError, UnicodeError, csv.Error) as exc:
        issues.add("csv_read_error", f"Could not read {label}: {exc}", location=str(path))
        return [], []
    return raw_header, rows


def check_exact_fields(
    value: dict[str, Any], expected: set[str], issues: Issues, label: str
) -> None:
    actual = set(value)
    if actual != expected:
        issues.add(
            "json_schema_mismatch",
            f"{label} top-level fields do not exactly match the contract",
            expected=sorted(expected),
            actual=sorted(actual),
        )


def check_equal(
    issues: Issues,
    code: str,
    message: str,
    actual: Any,
    expected: Any,
    *,
    location: str | None = None,
    unit_id: str | None = None,
    field: str | None = None,
) -> None:
    if actual != expected:
        issues.add(
            code,
            message,
            location=location,
            unit_id=unit_id,
            field=field,
            expected=expected,
            actual=actual,
        )


def check_sha(value: Any, issues: Issues, label: str) -> None:
    if not isinstance(value, str) or SHA256_RE.fullmatch(value) is None:
        issues.add("invalid_sha256", f"{label} is not a lowercase SHA-256 value", actual=value)


def find_manifest_file_key(
    files: dict[str, Any], path: Path, manifest_path: Path
) -> str | None:
    try:
        relative = path.resolve().relative_to(manifest_path.resolve().parent)
        relative_key = relative.as_posix()
        if relative_key in files:
            return relative_key
    except ValueError:
        pass
    matches = [key for key in files if Path(key).name == path.name]
    if len(matches) == 1:
        return matches[0]
    return None


def validate_file_against_manifest(
    path: Path,
    manifest_path: Path,
    files: dict[str, Any],
    issues: Issues,
    label: str,
) -> str | None:
    key = find_manifest_file_key(files, path, manifest_path)
    if key is None:
        issues.add(
            "manifest_file_missing_or_ambiguous",
            f"Could not uniquely match {label} to manifest.files",
            location=str(path),
        )
        return None
    metadata = files.get(key)
    if not isinstance(metadata, dict):
        issues.add("manifest_file_metadata_invalid", f"Invalid metadata for {key}")
        return key
    try:
        actual_bytes = path.stat().st_size
        actual_hash = sha256_file(path)
    except OSError as exc:
        issues.add("file_read_error", f"Could not hash {label}: {exc}", location=str(path))
        return key
    check_equal(
        issues,
        "file_size_mismatch",
        f"{label} byte count does not match manifest",
        actual_bytes,
        metadata.get("bytes"),
        location=str(path),
    )
    check_equal(
        issues,
        "file_hash_mismatch",
        f"{label} SHA-256 does not match manifest",
        actual_hash,
        metadata.get("sha256"),
        location=str(path),
    )
    return key


def _duplicate_values(values: Iterable[str]) -> list[str]:
    counts = Counter(values)
    return sorted(value for value, count in counts.items() if count > 1)


def validate_packet(
    *,
    snapshot_path: Path,
    manifest_path: Path,
    assignments_path: Path,
    workpack_path: Path,
    assignment_id: str,
    owner: str,
) -> dict[str, Any]:
    issues = Issues()
    snapshot = read_json(snapshot_path, issues, "SOURCE-SNAPSHOT.json")
    manifest = read_json(manifest_path, issues, "WORKSTREAM-MANIFEST.json")
    _, assignment_rows = read_csv(
        assignments_path, ASSIGNMENT_FIELDS, issues, "ASSIGNMENTS.csv"
    )
    _, workpack_rows = read_csv(workpack_path, WORKPACK_FIELDS, issues, "workpack")

    source_snapshot_sha = ""
    files: dict[str, Any] = {}
    if snapshot is not None:
        check_exact_fields(snapshot, SNAPSHOT_FIELDS, issues, "snapshot")
        source_snapshot_sha = str(snapshot.get("source_snapshot_sha256", ""))
        check_sha(source_snapshot_sha, issues, "snapshot.source_snapshot_sha256")
        check_equal(
            issues,
            "unsupported_source_snapshot",
            "snapshot is not the frozen collaboration source",
            source_snapshot_sha,
            SOURCE_SNAPSHOT_SHA256,
        )
        snapshot_core = {
            key: value
            for key, value in snapshot.items()
            if key not in {"source_snapshot_sha256", "created_at"}
        }
        check_equal(
            issues,
            "snapshot_self_hash_mismatch",
            "snapshot source hash does not match its canonical source fields",
            source_snapshot_sha,
            canonical_json_hash(snapshot_core),
        )
        fixed_values = [
            ("contract_version", CONTRACT_VERSION),
            ("steam_app_id", STEAM_APP_ID),
            ("steam_build_id", STEAM_BUILD_ID),
            ("original_data.bytes", ORIGINAL_DATA_BYTES),
            ("original_data.sha256", ORIGINAL_DATA_SHA256),
            ("original_font_bundle.bytes", ORIGINAL_FONT_BYTES),
            ("original_font_bundle.sha256", ORIGINAL_FONT_SHA256),
            ("term_count", 46_712),
            ("english_source_eligible_key_count", 45_855),
            ("blocked_no_meaningful_english_key_count", 852),
            ("blocked_non_english_source_key_count", 5),
            ("translation_unit_count", 27_891),
        ]
        for field, expected in fixed_values:
            if "." in field:
                parent, child = field.split(".", 1)
                container = snapshot.get(parent)
                actual = container.get(child) if isinstance(container, dict) else None
            else:
                actual = snapshot.get(field)
            check_equal(
                issues,
                "snapshot_fixed_value_mismatch",
                f"snapshot {field} is not the supported source",
                actual,
                expected,
                field=field,
            )
        policy = snapshot.get("language_policy")
        if not isinstance(policy, dict):
            issues.add(
                "snapshot_language_policy_invalid",
                "snapshot.language_policy must be an object",
            )
        else:
            check_equal(
                issues,
                "snapshot_language_policy_mismatch",
                "English slot 0 must be the sole meaning source",
                policy.get("meaning_source"),
                "english_slot_0_only",
            )
            check_equal(
                issues,
                "snapshot_language_policy_mismatch",
                "Simplified Chinese must remain forbidden as a translation source",
                policy.get("simplified_chinese_use"),
                "forbidden_for_translation",
            )
        eligible = snapshot.get("english_source_eligible_key_count")
        blocked_empty = snapshot.get("blocked_no_meaningful_english_key_count")
        blocked_non_english = snapshot.get("blocked_non_english_source_key_count")
        eligibility_counts = [eligible, blocked_empty, blocked_non_english]
        if all(isinstance(value, int) for value in eligibility_counts):
            check_equal(
                issues,
                "snapshot_count_mismatch",
                "eligible and both blocked key counts must total term_count",
                sum(eligibility_counts),
                snapshot.get("term_count"),
            )
        else:
            issues.add(
                "snapshot_count_type_invalid",
                "English-source eligibility counts must all be integers",
                expected={
                    "english_source_eligible_key_count": "integer",
                    "blocked_no_meaningful_english_key_count": "integer",
                    "blocked_non_english_source_key_count": "integer",
                },
                actual={
                    "english_source_eligible_key_count": eligible,
                    "blocked_no_meaningful_english_key_count": blocked_empty,
                    "blocked_non_english_source_key_count": blocked_non_english,
                },
            )
        check_sha(snapshot.get("seed_csv_sha256"), issues, "snapshot.seed_csv_sha256")
        audit = snapshot.get("audit_csv")
        if not isinstance(audit, dict):
            issues.add("snapshot_audit_metadata_invalid", "snapshot.audit_csv must be an object")
        else:
            check_sha(audit.get("sha256"), issues, "snapshot.audit_csv.sha256")
            if not isinstance(audit.get("bytes"), int) or audit.get("bytes", 0) <= 0:
                issues.add(
                    "snapshot_audit_metadata_invalid",
                    "snapshot.audit_csv.bytes must be positive",
                )

    if manifest is not None:
        check_exact_fields(manifest, MANIFEST_FIELDS, issues, "manifest")
        check_equal(
            issues,
            "manifest_contract_mismatch",
            "manifest contract_version does not match",
            manifest.get("contract_version"),
            CONTRACT_VERSION,
        )
        check_equal(
            issues,
            "manifest_snapshot_mismatch",
            "manifest and snapshot source hashes differ",
            manifest.get("source_snapshot_sha256"),
            source_snapshot_sha,
        )
        if snapshot is not None:
            check_equal(
                issues,
                "manifest_created_at_mismatch",
                "manifest and snapshot created_at values differ",
                manifest.get("created_at"),
                snapshot.get("created_at"),
            )
            counts = manifest.get("counts")
            if isinstance(counts, dict):
                check_equal(
                    issues,
                    "manifest_count_mismatch",
                    "manifest translation-unit count differs from snapshot",
                    counts.get("translation_units"),
                    snapshot.get("translation_unit_count"),
                )
                check_equal(
                    issues,
                    "manifest_count_mismatch",
                    "manifest source-key count differs from snapshot",
                    counts.get("source_keys"),
                    snapshot.get("term_count"),
                )
            else:
                issues.add("manifest_counts_invalid", "manifest.counts must be an object")
        check_equal(
            issues,
            "manifest_mutable_columns_mismatch",
            "manifest mutable columns do not exactly match the contract",
            manifest.get("mutable_workpack_columns"),
            MUTABLE_WORKPACK_FIELDS,
        )
        policy = manifest.get("policy")
        if not isinstance(policy, dict):
            issues.add("manifest_policy_invalid", "manifest.policy must be an object")
        else:
            check_equal(
                issues,
                "manifest_policy_mismatch",
                "manifest must declare English-only translation",
                policy.get("translation_source"),
                "english_only",
            )
            check_equal(
                issues,
                "manifest_policy_mismatch",
                "manifest must forbid split duplicate-English ownership",
                policy.get("duplicate_english_split_across_owners"),
                False,
            )
            check_equal(
                issues,
                "manifest_policy_mismatch",
                "manifest must not authorize game application",
                policy.get("game_apply_authorized"),
                False,
            )
        raw_files = manifest.get("files")
        if isinstance(raw_files, dict):
            files = raw_files
            for key, metadata in files.items():
                if not isinstance(key, str) or not isinstance(metadata, dict):
                    issues.add("manifest_file_metadata_invalid", "manifest.files entry is invalid")
                    continue
                if set(metadata) != {"bytes", "sha256"}:
                    issues.add(
                        "manifest_file_metadata_invalid",
                        f"manifest.files[{key!r}] must contain only bytes and sha256",
                    )
                if not isinstance(metadata.get("bytes"), int) or metadata.get("bytes", -1) < 0:
                    issues.add("manifest_file_metadata_invalid", f"Invalid byte count for {key}")
                check_sha(metadata.get("sha256"), issues, f"manifest.files[{key}].sha256")
        else:
            issues.add("manifest_files_invalid", "manifest.files must be an object")

    if files:
        validate_file_against_manifest(
            snapshot_path, manifest_path, files, issues, "SOURCE-SNAPSHOT.json"
        )
        validate_file_against_manifest(
            assignments_path, manifest_path, files, issues, "ASSIGNMENTS.csv"
        )
        validate_file_against_manifest(workpack_path, manifest_path, files, issues, "workpack")

    duplicate_assignment_pairs = _duplicate_values(
        f"{row['assignment_id']}\x1f{row['unit_id']}" for row in assignment_rows
    )
    for pair in duplicate_assignment_pairs:
        duplicate_assignment_id, duplicate_unit_id = pair.split("\x1f", 1)
        issues.add(
            "duplicate_assignment_unit",
            "ASSIGNMENTS.csv repeats an assignment/unit pair",
            unit_id=duplicate_unit_id,
            actual=duplicate_assignment_id,
        )

    allowed_assignment_statuses = {"issued", "returned", "accepted", "cancelled"}
    for index, row in enumerate(assignment_rows, start=2):
        if row["assignment_status"] not in allowed_assignment_statuses:
            issues.add(
                "invalid_assignment_status",
                "ASSIGNMENTS.csv contains an unknown status",
                location=f"{assignments_path}:{index}",
                unit_id=row["unit_id"],
                actual=row["assignment_status"],
            )
        check_sha(
            row["source_snapshot_sha256"],
            issues,
            f"ASSIGNMENTS.csv row {index} source_snapshot_sha256",
        )
        if re.fullmatch(r"u-[0-9a-f]{64}", row["unit_id"]) is None:
            issues.add(
                "invalid_assignment_unit_id",
                "ASSIGNMENTS.csv unit_id has an invalid format",
                location=f"{assignments_path}:{index}",
                actual=row["unit_id"],
            )
        check_equal(
            issues,
            "assignment_snapshot_mismatch",
            "Assignment source hash differs from SOURCE-SNAPSHOT.json",
            row["source_snapshot_sha256"],
            source_snapshot_sha,
            unit_id=row["unit_id"],
        )

    active_statuses = {"issued", "returned", "accepted"}
    active_by_unit: dict[str, list[dict[str, str]]] = {}
    for row in assignment_rows:
        if row["assignment_status"] in active_statuses:
            active_by_unit.setdefault(row["unit_id"], []).append(row)
    for unit_id, rows in active_by_unit.items():
        if unit_id and len(rows) > 1:
            issues.add(
                "unit_assigned_more_than_once",
                "A unit has more than one active assignment",
                unit_id=unit_id,
                actual=sorted({row["assignment_id"] for row in rows}),
            )

    selected = [row for row in assignment_rows if row["assignment_id"] == assignment_id]
    if not selected:
        issues.add(
            "assignment_not_found",
            "Requested assignment_id is absent from ASSIGNMENTS.csv",
            actual=assignment_id,
        )
    for row in selected:
        check_equal(
            issues,
            "assignment_owner_mismatch",
            "Assignment owner differs from the expected owner",
            row["owner"],
            owner,
            unit_id=row["unit_id"],
        )
        check_equal(
            issues,
            "assignment_not_issued",
            "Packet assignment must be in issued state",
            row["assignment_status"],
            "issued",
            unit_id=row["unit_id"],
        )
        if snapshot is not None:
            check_equal(
                issues,
                "assignment_issued_at_mismatch",
                "Assignment issued_at differs from snapshot created_at",
                row["issued_at"],
                snapshot.get("created_at"),
                unit_id=row["unit_id"],
            )

    duplicate_workpack_units = _duplicate_values(row["unit_id"] for row in workpack_rows)
    for unit_id in duplicate_workpack_units:
        issues.add("duplicate_workpack_unit", "Workpack repeats a unit_id", unit_id=unit_id)

    for index, row in enumerate(workpack_rows, start=2):
        unit_id = row["unit_id"]
        check_equal(
            issues,
            "workpack_assignment_mismatch",
            "Workpack row has the wrong assignment_id",
            row["assignment_id"],
            assignment_id,
            unit_id=unit_id,
        )
        check_equal(
            issues,
            "workpack_owner_mismatch",
            "Workpack row has the wrong owner",
            row["owner"],
            owner,
            unit_id=unit_id,
        )
        english = row["english"]
        english_hash = sha256_text(english)
        if not english.strip():
            issues.add(
                "empty_english",
                "Workpack units must have meaningful English",
                location=f"{workpack_path}:{index}",
                unit_id=unit_id,
            )
        check_equal(
            issues,
            "english_hash_mismatch",
            "english_sha256 does not match English text",
            row["english_sha256"],
            english_hash,
            unit_id=unit_id,
        )
        check_equal(
            issues,
            "unit_id_mismatch",
            "unit_id is not derived from the English SHA-256",
            unit_id,
            f"u-{english_hash}",
            unit_id=unit_id,
        )
        expected_signatures = signatures(english)
        for field, expected in expected_signatures.items():
            check_equal(
                issues,
                "english_signature_mismatch",
                f"{field} does not match English text",
                row[field],
                expected,
                unit_id=unit_id,
                field=field,
            )
        try:
            key_count = int(row["key_count"])
            if key_count <= 0 or str(key_count) != row["key_count"]:
                raise ValueError
        except ValueError:
            issues.add(
                "invalid_key_count",
                "key_count must be a canonical positive integer",
                unit_id=unit_id,
                actual=row["key_count"],
            )
        check_equal(
            issues,
            "packet_translation_not_empty",
            "Issued packet must have an empty Japanese translation",
            row["japanese_translation"],
            "",
            unit_id=unit_id,
        )
        check_equal(
            issues,
            "packet_status_mismatch",
            "Issued packet status must be untranslated",
            row["translation_status"],
            "untranslated",
            unit_id=unit_id,
        )
        check_equal(
            issues,
            "packet_notes_not_empty",
            "Issued packet translator_notes must be empty",
            row["translator_notes"],
            "",
            unit_id=unit_id,
        )

    selected_ids = [row["unit_id"] for row in selected]
    workpack_ids = [row["unit_id"] for row in workpack_rows]
    if set(selected_ids) != set(workpack_ids):
        issues.add(
            "assignment_workpack_unit_set_mismatch",
            "Assignment and workpack unit sets differ",
            expected=sorted(set(selected_ids) - set(workpack_ids)),
            actual=sorted(set(workpack_ids) - set(selected_ids)),
        )
    if selected_ids != workpack_ids:
        issues.add(
            "assignment_workpack_order_mismatch",
            "Assignment and workpack unit order differs",
        )

    assignments_scope = "unknown"
    if manifest is not None and isinstance(manifest.get("counts"), dict):
        owner_counts = manifest["counts"].get("initial_assignment_units")
        if isinstance(owner_counts, dict):
            check_equal(
                issues,
                "assignment_row_count_mismatch",
                "Selected assignment row count differs from manifest owner count",
                len(selected),
                owner_counts.get(owner),
            )
            check_equal(
                issues,
                "workpack_row_count_mismatch",
                "Workpack row count differs from manifest owner count",
                len(workpack_rows),
                owner_counts.get(owner),
            )
            numeric_counts = [value for value in owner_counts.values() if isinstance(value, int)]
            if len(numeric_counts) == len(owner_counts):
                actual_owner_counts = dict(Counter(row["owner"] for row in assignment_rows))
                expected_total = sum(numeric_counts)
                expected_owner_count = owner_counts.get(owner)
                if (
                    len(assignment_rows) == expected_total
                    and actual_owner_counts == owner_counts
                ):
                    assignments_scope = "full_ledger"
                elif (
                    isinstance(expected_owner_count, int)
                    and len(assignment_rows) == expected_owner_count
                    and actual_owner_counts == {owner: expected_owner_count}
                ):
                    assignments_scope = "owner_subset"
                else:
                    assignments_scope = "invalid"
                    issues.add(
                        "assignments_scope_mismatch",
                        (
                            "Assignments file is neither the complete manifest ledger "
                            "nor the exact expected-owner subset"
                        ),
                        expected={
                            "full_ledger": owner_counts,
                            "owner_subset": {owner: expected_owner_count},
                        },
                        actual=actual_owner_counts,
                    )
        else:
            issues.add(
                "manifest_assignment_counts_invalid",
                "manifest counts.initial_assignment_units must be an object",
            )
        owner_char_counts = manifest["counts"].get("initial_assignment_english_chars")
        if isinstance(owner_char_counts, dict):
            check_equal(
                issues,
                "workpack_english_char_count_mismatch",
                "Workpack English character count differs from manifest",
                sum(len(row["english"]) for row in workpack_rows),
                owner_char_counts.get(owner),
            )

    report = {
        "validator": "validate_packet",
        "validator_version": VALIDATOR_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "valid": not issues.items,
        "assignment_id": assignment_id,
        "owner": owner,
        "assignments_scope": assignments_scope,
        "source_snapshot_sha256": source_snapshot_sha,
        "inputs": {
            "snapshot": str(snapshot_path.resolve()),
            "manifest": str(manifest_path.resolve()),
            "assignments": str(assignments_path.resolve()),
            "workpack": str(workpack_path.resolve()),
        },
        "counts": {
            "assignment_rows_total": len(assignment_rows),
            "assignment_rows_selected": len(selected),
            "workpack_rows": len(workpack_rows),
            "errors": len(issues.items),
        },
        "errors": issues.items,
    }
    return report


def write_report(path: Path, report: dict[str, Any]) -> None:
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    descriptor, temp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    except BaseException:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def _write_csv(path: Path, fields: Sequence[str], rows: Iterable[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def run_self_test() -> dict[str, Any]:
    cases: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="validate-packet-") as temp:
        root = Path(temp)
        work = root / "work"
        work.mkdir()
        snapshot_path = root / "SOURCE-SNAPSHOT.json"
        manifest_path = root / "WORKSTREAM-MANIFEST.json"
        assignments_path = root / "ASSIGNMENTS.csv"
        workpack_path = work / "WORKPACK-TEST.csv"
        assignment_id = "selftest-a001"
        owner = "selftest-owner"
        created_at = "2026-08-14T00:00:00+09:00"
        snapshot_core = {
            "contract_version": CONTRACT_VERSION,
            "steam_app_id": STEAM_APP_ID,
            "steam_build_id": STEAM_BUILD_ID,
            "language_policy": {
                "meaning_source": "english_slot_0_only",
                "simplified_chinese_use": "forbidden_for_translation",
                "existing_japanese_seed": "reference_only_unreviewed",
            },
            "original_data": {"bytes": ORIGINAL_DATA_BYTES, "sha256": ORIGINAL_DATA_SHA256},
            "original_font_bundle": {
                "bytes": ORIGINAL_FONT_BYTES,
                "sha256": ORIGINAL_FONT_SHA256,
            },
            "audit_csv": {
                "bytes": 31_767_963,
                "sha256": (
                    "0039ed6fc4285443e03b958ceb42ddb2756ad34718e306310b80e666ac0c6c49"
                ),
            },
            "seed_csv_sha256": (
                "2fa1823cee0eb1ca3c9e82e0884f0341c1fecf721f51060bcf6418191897f559"
            ),
            "term_count": 46_712,
            "english_source_eligible_key_count": 45_855,
            "blocked_no_meaningful_english_key_count": 852,
            "blocked_non_english_source_key_count": 5,
            "translation_unit_count": 27_891,
        }
        snapshot_sha = canonical_json_hash(snapshot_core)
        snapshot = {
            **snapshot_core,
            "source_snapshot_sha256": snapshot_sha,
            "created_at": created_at,
        }
        snapshot_path.write_text(
            json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        english = "Open {0}\n"
        english_hash = sha256_text(english)
        assignment_row = {
            "assignment_id": assignment_id,
            "unit_id": f"u-{english_hash}",
            "owner": owner,
            "assignment_status": "issued",
            "issued_at": created_at,
            "source_snapshot_sha256": snapshot_sha,
        }
        workpack_row = {
            "assignment_id": assignment_id,
            "unit_id": f"u-{english_hash}",
            "owner": owner,
            "priority": "P0",
            "category_hint": "UI",
            "key_count": "1",
            "key_sample": "UI/Open",
            "english": english,
            "english_sha256": english_hash,
            **signatures(english),
            "japanese_translation": "",
            "translation_status": "untranslated",
            "translator_notes": "",
        }
        _write_csv(assignments_path, ASSIGNMENT_FIELDS, [assignment_row])
        _write_csv(workpack_path, WORKPACK_FIELDS, [workpack_row])
        files = {}
        for path in (snapshot_path, assignments_path, workpack_path):
            key = path.relative_to(root).as_posix()
            files[key] = {"bytes": path.stat().st_size, "sha256": sha256_file(path)}
        manifest = {
            "contract_version": CONTRACT_VERSION,
            "created_at": created_at,
            "source_snapshot_sha256": snapshot_sha,
            "policy": {
                "translation_source": "english_only",
                "duplicate_english_split_across_owners": False,
                "game_apply_authorized": False,
            },
            "mutable_workpack_columns": MUTABLE_WORKPACK_FIELDS,
            "counts": {
                "source_keys": 46_712,
                "translation_units": 27_891,
                "initial_assignment_units": {owner: 1, "other-owner": 1},
                "initial_assignment_english_chars": {
                    owner: len(english),
                    "other-owner": 1,
                },
            },
            "files": files,
        }
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

        valid_report = validate_packet(
            snapshot_path=snapshot_path,
            manifest_path=manifest_path,
            assignments_path=assignments_path,
            workpack_path=workpack_path,
            assignment_id=assignment_id,
            owner=owner,
        )
        cases.append(
            {
                "name": "valid_owner_subset_packet",
                "passed": (
                    valid_report["valid"]
                    and valid_report["assignments_scope"] == "owner_subset"
                ),
            }
        )
        report_path = root / "PACKET-VALIDATION.json"
        write_report(report_path, valid_report)
        written_report = json.loads(report_path.read_text(encoding="utf-8"))
        cases.append(
            {
                "name": "json_report_round_trip",
                "passed": (
                    written_report.get("valid") is True
                    and written_report.get("assignment_id") == assignment_id
                ),
            }
        )

        bad_counts_snapshot = dict(snapshot)
        bad_counts_snapshot["english_source_eligible_key_count"] += 1
        snapshot_path.write_text(
            json.dumps(bad_counts_snapshot, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        snapshot_key = snapshot_path.relative_to(root).as_posix()
        manifest["files"][snapshot_key] = {
            "bytes": snapshot_path.stat().st_size,
            "sha256": sha256_file(snapshot_path),
        }
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        bad_counts_report = validate_packet(
            snapshot_path=snapshot_path,
            manifest_path=manifest_path,
            assignments_path=assignments_path,
            workpack_path=workpack_path,
            assignment_id=assignment_id,
            owner=owner,
        )
        bad_counts_codes = {item["code"] for item in bad_counts_report["errors"]}
        cases.append(
            {
                "name": "eligibility_count_mismatch_rejected",
                "passed": (
                    not bad_counts_report["valid"]
                    and "snapshot_count_mismatch" in bad_counts_codes
                ),
            }
        )
        snapshot_path.write_text(
            json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        manifest["files"][snapshot_key] = {
            "bytes": snapshot_path.stat().st_size,
            "sha256": sha256_file(snapshot_path),
        }
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

        with workpack_path.open("a", encoding="utf-8", newline="") as handle:
            handle.write("tamper")
        tamper_report = validate_packet(
            snapshot_path=snapshot_path,
            manifest_path=manifest_path,
            assignments_path=assignments_path,
            workpack_path=workpack_path,
            assignment_id=assignment_id,
            owner=owner,
        )
        tamper_codes = {item["code"] for item in tamper_report["errors"]}
        cases.append(
            {
                "name": "tampered_workpack_rejected",
                "passed": not tamper_report["valid"] and "file_hash_mismatch" in tamper_codes,
            }
        )

        chinese_fields = [*WORKPACK_FIELDS, "chinese_reference"]
        chinese_row = {**workpack_row, "chinese_reference": "forbidden"}
        _write_csv(workpack_path, chinese_fields, [chinese_row])
        workpack_key = workpack_path.relative_to(root).as_posix()
        manifest["files"][workpack_key] = {
            "bytes": workpack_path.stat().st_size,
            "sha256": sha256_file(workpack_path),
        }
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        chinese_report = validate_packet(
            snapshot_path=snapshot_path,
            manifest_path=manifest_path,
            assignments_path=assignments_path,
            workpack_path=workpack_path,
            assignment_id=assignment_id,
            owner=owner,
        )
        chinese_codes = {item["code"] for item in chinese_report["errors"]}
        cases.append(
            {
                "name": "chinese_column_rejected",
                "passed": (
                    not chinese_report["valid"]
                    and "forbidden_chinese_column" in chinese_codes
                ),
            }
        )

    return {
        "validator": "validate_packet",
        "self_test": "pass" if all(case["passed"] for case in cases) else "fail",
        "cases": cases,
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Validate a Pax Autocratica English-only collaboration packet. "
            "The validator only reads the explicitly supplied packet files."
        )
    )
    parser.add_argument("--snapshot", type=Path, help="SOURCE-SNAPSHOT.json")
    parser.add_argument("--manifest", type=Path, help="WORKSTREAM-MANIFEST.json")
    parser.add_argument(
        "--assignments",
        "--ledger",
        dest="assignments",
        type=Path,
        help="ASSIGNMENTS.csv",
    )
    parser.add_argument("--workpack", type=Path, help="Assignment workpack CSV")
    parser.add_argument("--assignment-id", help="Expected assignment_id")
    parser.add_argument("--owner", help="Expected owner")
    parser.add_argument("--report", type=Path, help="Optional JSON report output")
    parser.add_argument("--self-test", action="store_true", help="Run isolated built-in tests")
    args = parser.parse_args(argv)
    if not args.self_test:
        missing = [
            option
            for option, value in (
                ("--snapshot", args.snapshot),
                ("--manifest", args.manifest),
                ("--assignments", args.assignments),
                ("--workpack", args.workpack),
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
    report = validate_packet(
        snapshot_path=args.snapshot,
        manifest_path=args.manifest,
        assignments_path=args.assignments,
        workpack_path=args.workpack,
        assignment_id=args.assignment_id,
        owner=args.owner,
    )
    if args.report:
        report_path = args.report.resolve()
        input_paths = {
            args.snapshot.resolve(),
            args.manifest.resolve(),
            args.assignments.resolve(),
            args.workpack.resolve(),
        }
        if report_path in input_paths:
            raise SystemExit("--report must not overwrite a packet input")
        write_report(args.report, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
