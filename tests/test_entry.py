import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QLockFile


class Entry(unittest.TestCase):
    def test_single_instance(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / "XianyuMonitor"
            home.mkdir()
            lock = QLockFile(str(home / "instance.lock"))
            self.assertTrue(lock.tryLock(0))
            try:
                p = subprocess.run(
                    [sys.executable, "main.py"],
                    env={
                        **os.environ,
                        "LOCALAPPDATA": directory,
                        "QT_QPA_PLATFORM": "offscreen",
                        "PYTHONIOENCODING": "utf-8",
                    },
                    timeout=15,
                    capture_output=True,
                    check=False,
                )
                self.assertIn("已运行", p.stderr.decode("utf-8", errors="replace"))
            finally:
                lock.unlock()
