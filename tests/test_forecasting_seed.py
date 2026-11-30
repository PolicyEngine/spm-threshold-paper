"""The forecasting seed's in-kind tables regenerate from its own receipts.

CI's other steps don't reach forecasting/, so a change to the paper's receipts
or to the seed's scripts could break these tables without a failure.
"""

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SEED = REPO / "forecasting"
# The seed's copies of these tables at db25f11, as forecasting/README.md
# records them.
TABLE_SHA256 = {
    "inkind_accounting.md": "3d6d1b6d71184310204f9271a97b650c6f47918c3a2c15047a2af26a0c4c383a",
    "inkind_growth.md": "a52a457bacbb37980e358e4ddb7145a8aad5c8754bc2664a9c5434f295d12a5e",
}


class ForecastingSeedTests(unittest.TestCase):
    def test_inkind_tables_regenerate_without_the_papers_receipts(self):
        """Run the generator from a tree that lacks the root data/inkind, so a
        generator that reads the paper's receipts fails."""
        with tempfile.TemporaryDirectory(prefix="spm-forecasting-seed-") as temp:
            root, output = Path(temp) / "repo", Path(temp) / "output"
            # The scripts find the repository from their resolved path, so
            # they are copied; they only read the data, so it is linked.
            shutil.copytree(
                SEED / "scripts", root / "forecasting/scripts", ignore=shutil.ignore_patterns("__pycache__")
            )
            (root / "forecasting/data").symlink_to(SEED / "data")
            (root / "data").mkdir()
            for path in (REPO / "data").iterdir():
                if path.name != "inkind":
                    (root / "data" / path.name).symlink_to(path)
            result = subprocess.run(
                [sys.executable, "-B", "forecasting/scripts/build_inkind_tables.py", "--output-root", str(output)],
                cwd=root,
                capture_output=True,
                text=True,
                check=False,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            for name, digest in TABLE_SHA256.items():
                generated = (output / "paper/tables" / name).read_bytes()
                self.assertEqual(generated, (SEED / "tables" / name).read_bytes(), name)
                self.assertEqual(hashlib.sha256(generated).hexdigest(), digest, name)


if __name__ == "__main__":
    unittest.main()
