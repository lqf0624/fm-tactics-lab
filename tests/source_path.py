"""Lets a test import the modules in src/."""
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
os.environ.setdefault('FM27_ENGINE_ROOT', str(ROOT/'private/engine'))
