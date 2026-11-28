"""Local previews and test servers must not share real session files."""

import os
import subprocess
import sys
from pathlib import Path


def test_sessions_path_can_be_isolated(tmp_path):
    path = tmp_path / "fictional-sessions.json"
    env = {**os.environ, "BUDGET_SESSIONS_PATH": str(path)}
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from src.helpers import SESSIONS_FILE; print(SESSIONS_FILE)",
        ],
        env=env,
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == str(path)
