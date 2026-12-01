import os
from pathlib import Path
import subprocess
import sys
import pytest

from sqlalchemy import create_engine, text


@pytest.mark.parametrize('reserved_until', [None, 10000020])
def test_member_number_migration_preserves_accounts_and_assigns_registration_order(tmp_path, reserved_until):
    url = 'sqlite+pysqlite:///' + str(tmp_path / 'member-no.sqlite3')
    env = {**os.environ, 'DATABASE_URL': url}
    root = Path(__file__).resolve().parents[1]
    def migrate(target):
        result = subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', target], cwd=root, env=env, capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
    migrate('a9b0c1d2e3f4')
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO members(id,nickname,status,created_at) VALUES ('older','old','ACTIVE','2026-01-01'),('newer','new','DISABLED','2026-01-02')"))
        connection.execute(text("INSERT INTO member_accounts(member_id,principal_cents,gift_cents,updated_at) VALUES ('older',8300,200,CURRENT_TIMESTAMP)"))
        connection.execute(text("INSERT INTO member_identities(id,appid,openid,member_id,created_at) VALUES ('i','app','open','older',CURRENT_TIMESTAMP)"))
        if reserved_until:
            connection.execute(text('CREATE TABLE member_number_sequence (id INTEGER PRIMARY KEY, last_number INTEGER NOT NULL)'))
            connection.execute(text('INSERT INTO member_number_sequence VALUES (1,:last)'), {'last': reserved_until})
    migrate('head'); migrate('head')
    with engine.connect() as connection:
        start = reserved_until or 10000000
        assert connection.execute(text('SELECT member_no FROM members ORDER BY created_at')).scalars().all() == [start+1,start+2]
        assert connection.execute(text('SELECT last_number FROM member_number_sequence WHERE id=1')).scalar() == start+2
        assert tuple(connection.execute(text("SELECT principal_cents,gift_cents FROM member_accounts WHERE member_id='older'")).one()) == (8300,200)
        assert connection.execute(text("SELECT member_id FROM member_identities WHERE id='i'")).scalar() == 'older'
    engine.dispose()
