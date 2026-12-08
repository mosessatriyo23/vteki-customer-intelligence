"""Unit tests verifying Alembic revision alignment for rollback script 0027/0028."""

from __future__ import annotations

from alembic.config import Config
from alembic.script import ScriptDirectory

from scripts import verify_prediction_usage_migration_rollback as rollback_script


def test_rollback_script_revisions_match_alembic_chain():
    config = Config("alembic.ini")
    scripts = ScriptDirectory.from_config(config)

    heads = scripts.get_heads()
    assert heads == [rollback_script.EXPAND_CODE_REVISION]

    rev_0028 = scripts.get_revision(rollback_script.EXPAND_CODE_REVISION)
    assert rev_0028 is not None
    assert rev_0028.down_revision == rollback_script.USAGE_REVISION

    rev_0027 = scripts.get_revision(rollback_script.USAGE_REVISION)
    assert rev_0027 is not None
    assert rev_0027.down_revision == rollback_script.BASE_REVISION
