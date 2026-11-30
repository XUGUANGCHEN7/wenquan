import os
from pathlib import Path
import subprocess
import sys

import pytest
from sqlalchemy import inspect


@pytest.mark.parametrize('initialized', [False, True])
def test_cursor_upgrade_handles_missing_or_initialized_table_without_losing_data(client, db, initialized):
    from app.modules.access.models import Locker, LockerAllocationCursor
    if initialized:
        db.add(LockerAllocationCursor(zone='MALE', last_number='M007'))
        db.commit()
    else:
        LockerAllocationCursor.__table__.drop(db.bind)
    before = db.get(Locker, 'locker-001').number
    env = {**os.environ, 'DATABASE_URL': db.bind.url.render_as_string(hide_password=False)}
    for command, target in [('stamp', 'f8a9b0c1d2e3'), ('upgrade', 'head'), ('upgrade', 'head')]:
        result = subprocess.run([sys.executable, '-m', 'alembic', command, target],
                                cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
    assert 'locker_allocation_cursors' in inspect(db.bind).get_table_names()
    db.expire_all()
    assert db.get(Locker, 'locker-001').number == before
    cursor = db.get(LockerAllocationCursor, 'MALE')
    assert cursor.last_number == 'M007' if initialized else cursor is None
