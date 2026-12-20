"""Hermes plugin entry point."""

import sys
from pathlib import Path

try:  # loaded by the Hermes plugin loader as a package
    from .hermes_job_search.plugin import register
except ImportError:  # imported as a plain top-level module (tests, scripts)
    _ROOT = str(Path(__file__).resolve().parent)
    if _ROOT not in sys.path:
        sys.path.insert(0, _ROOT)
    from hermes_job_search.plugin import register

__all__ = ["register"]
