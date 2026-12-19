#!/usr/bin/env python3
"""Compatibility entry for workspace-owned scheduler tests."""
from pathlib import Path
import runpy
root=Path(__file__).resolve().parents[3]
while not (root/'workspace.lock.json').is_file() and root!=root.parent:root=root.parent
runpy.run_path(str(root/'tests/test_build_graph.py'),run_name='__main__')
