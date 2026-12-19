"""NFR-03: подтвержденные HTTP-записи переживают остановку процесса Uvicorn."""

import subprocess
import sys
from pathlib import Path


def test_api_records_survive_process_restart() -> None:
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run(
        [sys.executable, str(root / "scripts" / "verify_runtime.py"), "restart"],
        cwd=root,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=150,
        check=False,
    )
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
    assert "NFR-03: PASS" in result.stdout
    print(result.stdout)
