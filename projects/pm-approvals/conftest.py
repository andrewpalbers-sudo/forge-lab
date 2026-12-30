"""Lets `pytest projects/pm-approvals` run from the repo root as well as from this folder."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
