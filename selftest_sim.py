"""End-to-end test of sik_tool against simulated radios (one process so sim state persists)."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sik_tool import main  # noqa: E402

prof = os.path.join(tempfile.gettempdir(), "sik_selftest_profile.json")
steps = [
    ("list ports", ["--sim", "list"], 0),
    ("info SIM2 (115200, found by auto-baud)", ["--sim", "info", "SIM2"], 0),
    ("verify before pairing -> remote not responding", ["--sim", "verify", "SIM1"], 2),
    ("firmware mismatch SIM1 vs SIM3", ["--sim", "pair", "SIM1", "SIM3", "--no-verify"], 2),
    ("dry-run pair (no writes)", ["--sim", "--dry-run", "pair", "SIM1", "SIM2", "--no-verify"], 0),
    ("set NETID on A", ["--sim", "set", "SIM1", "NETID=42", "TXPOWER=17"], 0),
    ("bad value rejected", ["--sim", "set", "SIM1", "NETID=9999"], 2),
    ("save profile", ["--sim", "save-profile", "SIM1", prof, "--extra", "S4"], 0),
    ("pair A->B with extra from profile + verify", ["--sim", "pair", "SIM1", "SIM2", "--profile", prof], 0),
    ("verify again", ["--sim", "verify", "SIM1", "--extra", "S4"], 0),
]
failed = 0
for name, argv, want in steps:
    print(f"\n######## {name}: sik_tool {' '.join(argv)}")
    rc = main(argv)
    ok = rc == want
    failed += not ok
    print(f"######## -> rc={rc} expected={want} {'PASS' if ok else 'FAIL'}")
print(f"\n{len(steps) - failed}/{len(steps)} passed")
sys.exit(1 if failed else 0)
