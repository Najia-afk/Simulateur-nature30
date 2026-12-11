import json
from pathlib import Path
import uuid

import pytest

from scripts import import_golden


def golden_files(folder: Path):
    run_id = str(uuid.uuid4())
    manifest = {
        "schema_version": 1,
        "run_id": run_id,
        "source_hash": "b" * 64,
        "row_count": 1,
        "source_row_counts": {"hr_directory": 1, "finance_payroll": 1},
        "models": ["stg_demo_hr", "stg_demo_finance"],
        "quality_checks": {
            "duplicate_hr_key": 0,
            "duplicate_finance_key": 0,
            "missing_payroll": 0,
            "missing_hr_record": 0,
            "source_reconciliation_mismatch": 0,
            "invalid_hr_fields": 0,
            "invalid_payroll_fields": 0,
        },
    }
    row = {
        "matricule": "SYN-0001",
        "first_name": "Gabrielle",
        "last_name": "Ulrich",
        "department": "Finance",
        "team": "Comptabilité",
        "birth_date": "1974-09-20",
        "hire_date": "2008-09-06",
        "job_title": "Directrice Finance",
        "is_manager": True,
        "etp": "0.60",
        "annual_salary": "168000.00",
    }
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (folder / "golden_roster.ndjson").write_text(
        json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return manifest, row


def test_golden_import_posts_one_authenticated_api_request(tmp_path, monkeypatch):
    manifest, row = golden_files(tmp_path)
    calls = []

    class Response:
        status = 201

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self, size):
            assert size == 64 * 1024 + 1
            return json.dumps({
                "status": "imported",
                "run_id": manifest["run_id"],
                "imported_count": 1,
            }).encode()

    def fake_urlopen(request, timeout, context):
        calls.append((request, timeout, context))
        return Response()

    monkeypatch.setattr(import_golden, "urlopen", fake_urlopen)
    result = import_golden.import_golden(
        tmp_path, "https://nature30.example.invalid", "synthetic-token"
    )

    request, timeout, _context = calls[0]
    sent = json.loads(request.data)
    assert request.full_url == "https://nature30.example.invalid/api/v1/roster/import"
    assert request.get_header("Authorization") == "Bearer synthetic-token"
    assert timeout == 30
    assert sent["run_id"] == manifest["run_id"]
    assert sent["employees"] == [row]
    assert result["status"] == "imported"


def test_golden_import_rejects_nonzero_quality_and_non_https_urls(tmp_path):
    manifest, _row = golden_files(tmp_path)
    manifest["quality_checks"]["missing_payroll"] = 1
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="Golden manifest or rows"):
        import_golden.load_golden(tmp_path)

    with pytest.raises(ValueError, match="HTTPS origin"):
        import_golden.import_golden(tmp_path, "http://nature30.example.invalid", "token")
