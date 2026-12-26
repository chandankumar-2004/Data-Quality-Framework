# %% [1]
# End-to-end demo in a notebook. Equivalent to: python run_all.py
import subprocess
import sys
from pathlib import Path

# notebooks run with cwd = notebooks/, the pipeline lives one level up
ROOT = Path.cwd()
if ROOT.name == "notebooks":
    ROOT = ROOT.parent
print("project root:", ROOT)

# %% [2] full pipeline: generate -> load -> profile -> baseline -> inject -> validate
subprocess.run([sys.executable, "run_all.py"], check=True, cwd=ROOT)

# %% [3] show the headline numbers from the generated report
print((ROOT / "outputs" / "validation_report.md").read_text(encoding="utf-8"))