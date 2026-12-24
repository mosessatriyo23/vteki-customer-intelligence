"""Offline safety checks; these do not substitute for PostgreSQL acceptance."""

from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts.run_synthetic_isolated_publish import extract_source_package, run

PACKAGE = Path("fixtures/demo_packages/SINTETIS-demo100-20261203.zip")


def test_acknowledgement_required_before_session_access():
    def forbidden():
        pytest.fail("must not open a database session")

    with pytest.raises(ValueError, match="isolated_database"):
        run(forbidden)


def test_sqlite_is_rejected_not_used_as_pg_acceptance():
    from sqlalchemy import create_engine, inspect
    from sqlalchemy.orm import sessionmaker

    engine = create_engine("sqlite://")
    try:
        with pytest.raises(ValueError, match="Only isolated PostgreSQL"):
            run(sessionmaker(bind=engine), isolated_database=True)
        assert inspect(engine).get_table_names() == []
    finally:
        engine.dispose()


def test_checksum_failure_before_extraction(tmp_path):
    archive = tmp_path / "bad.zip"
    archive.write_bytes(b"not the approved package")
    with pytest.raises(ValueError, match="checksum"):
        extract_source_package(archive, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_extracts_only_verified_source_files(tmp_path):
    source = extract_source_package(PACKAGE, tmp_path / "source")
    assert len(list(source.iterdir())) == 11
    assert (source / "crm_customers.csv").is_file()
    assert not (source / "mapping.csv").exists()


def test_refreshed_package_is_pinned_and_extracts_only_source_files(tmp_path):
    from scripts.run_synthetic_isolated_publish import KNOWN_PACKAGES

    name = "SINTETIS-demo100-20261205.zip"
    digest, cutoff = KNOWN_PACKAGES[name]
    assert cutoff.isoformat() == "2026-12-05T23:59:59+07:00"
    source = extract_source_package(PACKAGE.with_name(name), tmp_path / "s", digest)
    assert len(list(source.iterdir())) == 11
    with pytest.raises(ValueError, match="checksum"):
        extract_source_package(PACKAGE, tmp_path / "other", digest)


def test_unknown_package_name_is_rejected_before_session_access():
    def forbidden():
        pytest.fail("must not open a database session")

    with pytest.raises(ValueError, match="Unknown demo package"):
        run(forbidden, isolated_database=True, package_name="other.zip")


@pytest.mark.parametrize("kind", ["members", "uncompressed"])
def test_archive_limits_before_extraction(tmp_path, monkeypatch, kind):
    import hashlib

    import scripts.run_synthetic_isolated_publish as runner

    archive = tmp_path / "large.zip"
    with ZipFile(archive, "w") as zipped:
        if kind == "members":
            for i in range(65):
                zipped.writestr(f"file{i}", "x")
        else:
            zipped.writestr("large", "x" * (8 * 1024 * 1024 + 1))
    monkeypatch.setattr(
        runner, "PACKAGE_SHA256", hashlib.sha256(archive.read_bytes()).hexdigest()
    )
    with pytest.raises(ValueError, match="Archive limits"):
        extract_source_package(archive, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_traversal_rejected_even_with_matching_checksum(tmp_path, monkeypatch):
    import hashlib

    import scripts.run_synthetic_isolated_publish as runner

    archive = tmp_path / "traversal.zip"
    with ZipFile(archive, "w") as zipped:
        zipped.writestr("../escape.csv", "bad")
    monkeypatch.setattr(
        runner, "PACKAGE_SHA256", hashlib.sha256(archive.read_bytes()).hexdigest()
    )
    with pytest.raises(ValueError, match="Unsafe archive"):
        extract_source_package(archive, tmp_path / "out")
    assert not (tmp_path / "escape.csv").exists()
