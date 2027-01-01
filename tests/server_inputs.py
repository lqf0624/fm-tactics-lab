"""The tactics server for tests that need it.

It loads the private inputs described in docs/DEVELOPMENT.md. Without them these tests are skipped.
FM27_ENGINE_ROOT can name another engine folder and FM27_GAME_ROOT the game to check against.
No test starts the game's engine.
"""
import copy
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
ENGINE = Path(os.environ.get('FM27_ENGINE_ROOT', ''))
if not (ENGINE/'fm27_native/editor_manual_default.json').is_file():
    ENGINE = ROOT/'private/engine'
CATALOG = ROOT/'src/tactics_ui/catalog.json'
if not CATALOG.is_file() and (ROOT/'private/catalog.json').is_file():
    shutil.copy2(ROOT/'private/catalog.json', CATALOG)
if not CATALOG.is_file() or not (ENGINE/'fm27_native/editor_manual_default.json').is_file():
    raise unittest.SkipTest('needs the private inputs, see docs/DEVELOPMENT.md')
os.environ['FM27_ENGINE_ROOT'] = str(ENGINE)
if 'FM27_DESKTOP_DATA' not in os.environ:
    os.environ['FM27_DESKTOP_DATA'] = tempfile.mkdtemp(prefix='fm27-tests-')
os.environ.setdefault('FM27_UI_LANGUAGE', 'en')

import fm27_tactics_server as app


def scenario(name='Mine', mentality=None, **changes):
    value = copy.deepcopy(app.DEFAULT)
    value['teams'][0]['tactic_name'] = name
    if mentality:
        value['teams'][0]['mentality'] = mentality
    return app.validate_scenario({**value, **changes})
