"""Exercise the copied generator's CLI without starting Python per mutation."""

import runpy
import sys
from contextlib import chdir
from unittest.mock import patch


def assert_rejected(test, script, output, problem):
    # Use the real entry point, including argument parsing and error handling.
    args = [str(script), "--output-root", str(output)]
    with chdir(script.parents[2]), patch.object(sys, "argv", args):
        with test.assertRaises(SystemExit) as failure:
            runpy.run_path(str(script), run_name="__main__")
    # Exiting with a diagnostic string writes it to stderr and returns status 1.
    test.assertIsInstance(failure.exception.code, str)
    test.assertIn(problem, failure.exception.code)
    test.assertFalse(output.exists())
