"""Atomic-write robustness: transient Windows sharing errors must not kill a run.

On Windows, `os.replace` fails with WinError 5/32 when antivirus, the search
indexer or an editor briefly holds a handle on the destination file. A long
live run writes state.json after every step, so a single transient failure
used to abort the whole experiment (observed 2026-11-30 on
live-haizi-compact-03).
"""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from poetry_agent.style.corpus import replace_with_retry, write


def _winerror(code: int) -> OSError:
    exc = OSError(code, "access denied")
    exc.winerror = code
    return exc


class ReplaceRetryTests(unittest.TestCase):
    def test_retries_transient_sharing_violation(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "a.tmp"
            dst = Path(tmp) / "a.json"
            src.write_text("{}", encoding="utf-8")
            real = os.replace
            calls = {"n": 0}

            def flaky(a, b):
                calls["n"] += 1
                if calls["n"] <= 2:
                    raise _winerror(5)
                return real(a, b)

            with mock.patch("poetry_agent.style.corpus.os.replace", side_effect=flaky):
                replace_with_retry(src, dst)
            self.assertEqual(calls["n"], 3)
            self.assertEqual(dst.read_text(encoding="utf-8"), "{}")

    def test_non_transient_error_is_raised_immediately(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "a.tmp"
            dst = Path(tmp) / "a.json"
            src.write_text("{}", encoding="utf-8")
            boom = OSError(2, "no such file")
            with mock.patch("poetry_agent.style.corpus.os.replace", side_effect=boom) as patched:
                with self.assertRaises(OSError):
                    replace_with_retry(src, dst)
            self.assertEqual(patched.call_count, 1)

    def test_write_survives_one_denial(self):
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "state.json"
            real = os.replace
            calls = {"n": 0}

            def flaky(a, b):
                calls["n"] += 1
                if calls["n"] == 1:
                    raise _winerror(32)
                return real(a, b)

            with mock.patch("poetry_agent.style.corpus.os.replace", side_effect=flaky):
                write(dst, {"generation": 3})
            self.assertIn('"generation": 3', dst.read_text(encoding="utf-8"))
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ["state.json"])


if __name__ == "__main__":
    unittest.main()
