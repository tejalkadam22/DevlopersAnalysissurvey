"""One-click pipeline:  ETL -> OLAP -> Decision Tree -> diagram.   Usage: python run_all.py"""
import subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent
for step in ["etl/build_warehouse.py", "olap/olap_analysis.py", "ml/decision_tree.py", "docs/draw_star_schema.py"]:
    print(f"\n===== {step} =====", flush=True)
    subprocess.run([sys.executable, str(ROOT / step)], check=True)
print("\nAll done. See outputs/ and docs/.")
