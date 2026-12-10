"""Lets `pytest projects/cc-grader` run from the repo root as well as from this folder."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
