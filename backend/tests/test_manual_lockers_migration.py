import os
from pathlib import Path
import subprocess
import sys


def test_manual_lockers_upgrade_is_compatible_with_initialized_metadata(client, db):
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "DATABASE_URL": db.bind.url.render_as_string(hide_password=False)}
    for command, target in [("stamp", "d6e7f8a9b0c1"), ("upgrade", "head"), ("upgrade", "head")]:
        result = subprocess.run([sys.executable,"-m","alembic",command,target],cwd=root,env=env,capture_output=True,text=True)
        assert result.returncode == 0, result.stderr
    from app.modules.access.models import Locker
    assert db.get(Locker,"locker-001").zone == "FEMALE"
