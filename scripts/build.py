#!/usr/bin/env python3
"""Compatibility import/entry; scheduling belongs to histb-workspace."""
import os
from pathlib import Path
import runpy
workspace=Path(os.environ.get('HISTB_WORKSPACE_ROOT',Path(__file__).resolve().parents[2]))
while not (workspace/'workspace.lock.json').is_file() and workspace != workspace.parent:workspace=workspace.parent
if not (workspace/'workspace.lock.json').is_file():raise SystemExit('Set HISTB_WORKSPACE_ROOT')
globals().update(runpy.run_path(str(workspace/'scripts/build.py'),run_name=__name__))
