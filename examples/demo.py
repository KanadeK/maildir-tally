"""Prove duplicate loss is detected even when message IDs and set membership match."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    for name in ["before", "after"]:
        for bucket in ["cur", "new", "tmp"]:
            (root / name / bucket).mkdir(parents=True)
    message = b"Message-ID: <synthetic@example.invalid>\r\nSubject: Demo\r\n\r\nHello.\r\n"
    (root / "before" / "cur" / "original").write_bytes(message)
    (root / "before" / "new" / "duplicate").write_bytes(message)
    (root / "after" / "cur" / "renamed").write_bytes(message)
    command = [
        sys.executable,
        "-m",
        "maildir_tally",
        str(root / "before"),
        str(root / "after"),
        "--json",
    ]
    first = subprocess.run(command, capture_output=True, text=True, check=False)  # noqa: S603
    report = json.loads(first.stdout)
    assert first.returncode == 1 and report["missing_copies"] == 1, first.stdout + first.stderr
    assert "Subject" not in first.stdout and "synthetic@example" not in first.stdout
    print("One duplicate lost: exit=1, missing_copies=1")
    (root / "after" / "new" / "restored-copy").write_bytes(message)
    second = subprocess.run(command, capture_output=True, text=True, check=False)  # noqa: S603
    assert second.returncode == 0, second.stdout + second.stderr
    print("Both copies present with new filenames: exit=0")
