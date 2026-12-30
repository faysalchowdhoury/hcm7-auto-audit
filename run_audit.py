"""Run the audit from a fresh clone: ``python run_audit.py``."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from src.hcm7audit.cli import main  # noqa: E402

raise SystemExit(main())
