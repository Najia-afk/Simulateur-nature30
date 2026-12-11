"""Import one validated Golden roster through Nature 30's authenticated API."""
import argparse
import json
import os
import re
import ssl
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from uuid import UUID


_FIELDS = {
    "matricule", "first_name", "last_name", "department", "team",
    "birth_date", "hire_date", "job_title", "is_manager", "etp", "annual_salary",
}
_QUALITY_RULES = {
    "duplicate_hr_key", "duplicate_finance_key", "missing_payroll",
    "missing_hr_record", "source_reconciliation_mismatch",
    "invalid_hr_fields", "invalid_payroll_fields",
}


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def load_golden(output_dir):
    try:
        manifest = json.loads(
            (output_dir / "manifest.json").read_text(encoding="utf-8"),
            object_pairs_hook=_unique_object,
        )
        if not isinstance(manifest, dict) or set(manifest) != {
            "schema_version", "run_id", "source_hash", "row_count",
            "source_row_counts", "models", "quality_checks",
        }:
            raise ValueError()
        if type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1:
            raise ValueError()
        if (not isinstance(manifest["run_id"], str)
                or str(UUID(manifest["run_id"])) != manifest["run_id"]):
            raise ValueError()
        if not isinstance(manifest["source_hash"], str) or not re.fullmatch(
            r"[a-f0-9]{64}", manifest["source_hash"]
        ):
            raise ValueError()
        if type(manifest["row_count"]) is not int or not 1 <= manifest["row_count"] <= 10000:
            raise ValueError()
        checks = manifest["quality_checks"]
        if (not isinstance(checks, dict) or set(checks) != _QUALITY_RULES
                or any(type(count) is not int or count != 0 for count in checks.values())):
            raise ValueError()
        source_counts = manifest["source_row_counts"]
        if (not isinstance(source_counts, dict)
                or set(source_counts) != {"hr_directory", "finance_payroll"}
                or any(type(count) is not int or count != manifest["row_count"]
                       for count in source_counts.values())):
            raise ValueError()
        rows = []
        with (output_dir / "golden_roster.ndjson").open(encoding="utf-8") as source:
            for line_number, line in enumerate(source, start=1):
                if len(line) > 4096 or not line.strip():
                    raise ValueError(f"invalid row {line_number}")
                row = json.loads(line, object_pairs_hook=_unique_object)
                if not isinstance(row, dict) or set(row) != _FIELDS:
                    raise ValueError(f"invalid row {line_number}")
                rows.append(row)
                if len(rows) > manifest["row_count"]:
                    raise ValueError("Golden row count does not match manifest")
        if len(rows) != manifest["row_count"]:
            raise ValueError("Golden row count does not match manifest")
        return manifest, rows
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, TypeError) as error:
        raise ValueError("Golden manifest or rows are invalid") from error


def import_golden(output_dir, api_url, token, ca_bundle=None):
    parsed = urlparse(api_url)
    if (parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
        raise ValueError("API URL must be an HTTPS origin without credentials or path")
    if not token or len(token) > 16384:
        raise ValueError("NATURE30_BEARER_TOKEN is missing or invalid")
    manifest, rows = load_golden(output_dir)
    payload = {
        "schema_version": manifest["schema_version"],
        "run_id": manifest["run_id"],
        "source_hash": manifest["source_hash"],
        "employees": rows,
    }
    request = Request(
        api_url.rstrip("/") + "/api/v1/roster/import",
        data=json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    context = ssl.create_default_context(cafile=ca_bundle) if ca_bundle else ssl.create_default_context()
    try:
        with urlopen(request, timeout=30, context=context) as response:
            body = response.read(64 * 1024 + 1)
            if len(body) > 64 * 1024:
                raise ValueError("API response is too large")
            result = json.loads(body)
            if (response.status not in (200, 201) or not isinstance(result, dict)
                    or result.get("run_id") != manifest["run_id"]
                    or result.get("imported_count") != manifest["row_count"]
                    or result.get("status") not in {"imported", "already_imported"}):
                raise ValueError("API response does not match the Golden manifest")
            return result
    except HTTPError as error:
        raise ValueError(f"API import failed with HTTP {error.code}") from error
    except (URLError, TimeoutError, OSError) as error:
        raise ValueError("Nature 30 API request failed") from error


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--api-url", default=os.environ.get("NATURE30_API_URL"))
    parser.add_argument("--ca-bundle", type=Path)
    args = parser.parse_args(argv)
    token = os.environ.get("NATURE30_BEARER_TOKEN")
    if not args.api_url:
        parser.error("--api-url or NATURE30_API_URL is required")
    try:
        result = import_golden(args.output_dir, args.api_url, token, args.ca_bundle)
    except ValueError as error:
        print(f"Golden import failed: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
