"""Run after editing balance.json to refresh the dependency-free HUD copy."""
from pathlib import Path

root = Path(__file__).parent
module = root / "bond_engine.js"
source = module.read_text(encoding="utf8")
prefix, rest = source.split("const balance = ", 1)
_, suffix = rest.split(";", 1)
table = (root / "balance.json").read_text(encoding="utf8").strip()
module.write_text(prefix + "const balance = " + table + ";" + suffix, encoding="utf8")
