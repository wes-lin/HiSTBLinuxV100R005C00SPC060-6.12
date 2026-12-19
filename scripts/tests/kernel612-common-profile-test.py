#!/usr/bin/env python3
"""Real DT mutations: reserved memory, overlap rejection and idempotence."""
import importlib.util
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("profile", ROOT / "scripts/kernel612/build/common-profile.py")
profile = importlib.util.module_from_spec(spec)
spec.loader.exec_module(profile)
with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)
    source = root / "test.dts"
    tree = root / "test.dtb"
    source.write_text('''/dts-v1/; / { #address-cells=<2>; #size-cells=<2>;
      chosen {}; reserved-memory { #address-cells=<2>; #size-cells=<2>; ranges;
        atf@4400000 {reg=<0 0x04400000 0 0x20000>; no-map;};
      };
    };''')
    def compile_tree():
        subprocess.run(["dtc", "-I", "dts", "-O", "dtb", "-o", str(tree), str(source)], check=True)
    compile_tree()
    profile.dtb(tree)
    before = tree.read_bytes()
    profile.dtb(tree)
    assert tree.read_bytes() == before
    assert profile.run("fdtget", "-t", "x", tree, "/reserved-memory/boot-logo@3c000000", "reg") == "0 3c000000 0 4000000"
    assert profile.run("fdtget", "-t", "s", tree, "/chosen", "hisilicon,boot-logo-handoff") == "restore-v1"
    source.write_text(source.read_text().replace("0x04400000", "0x3c000000"))
    compile_tree()
    try: profile.dtb(tree)
    except ValueError: pass
    else: raise AssertionError("overlapping firmware reservation accepted")
    source.write_text(source.read_text().replace("#size-cells=<2>; ranges;", "#size-cells=<1>; ranges;"))
    compile_tree()
    try: profile.dtb(tree)
    except ValueError: pass
    else: raise AssertionError("wrong address/size geometry accepted")
print("PASS: common Logo DT, idempotence, overlap rejection and geometry gates")
