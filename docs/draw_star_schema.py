"""Draws docs/star_schema.png (dimensional model diagram)."""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

OUT = Path(__file__).resolve().parent / "star_schema.png"
fig, ax = plt.subplots(figsize=(15, 11)); ax.set_xlim(0, 150); ax.set_ylim(0, 122); ax.axis("off")

def box(x, y, w, h, title, rows, color):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.3", fc="#fdfdff", ec=color, lw=2, zorder=2))
    ax.add_patch(FancyBboxPatch((x, y + h - 5), w, 5, boxstyle="round,pad=0.3", fc=color, ec=color, zorder=3))
    ax.text(x + w / 2, y + h - 2.5, title, ha="center", va="center", color="white", fontsize=10, fontweight="bold", zorder=4)
    for i, r in enumerate(rows):
        ax.text(x + 1.5, y + h - 8.5 - i * 3.3, r, fontsize=7.6, va="center", family="monospace", zorder=4)

def link(p, q, color="#555", dashed=False):
    ax.annotate("", xy=q, xytext=p, zorder=1,
                arrowprops=dict(arrowstyle="-|>", color=color, lw=1.4, ls="--" if dashed else "-"))

# fact table in the centre (x 52-98, y 34-96)
box(52, 34, 46, 62, "FACT_RESPONSE (grain: 1 respondent)", [
    "PK response_key", "FK country_key", "FK education_key", "FK work_key", "FK experience_key",
    "FK demographic_key", "-- measures --", "annual_comp_usd", "years_coding", "years_coding_pro",
    "work_exp_years", "num_languages_used", "num_languages_want", "num_databases_used", "num_devtypes",
    "response_count"], "#c0392b")
# dimensions
box(4, 98, 40, 20, "DIM_COUNTRY", ["PK country_key", "continent (L1)", "country   (L2)"], "#2c6fbb")
box(55, 100, 40, 20, "DIM_EDUCATION", ["PK education_key", "education_group (L1)", "education_level (L2)"], "#2c6fbb")
box(106, 94, 40, 26, "DIM_WORK", ["PK work_key", "main_branch", "employment_type", "remote_work", "org_size", "org_size_group"], "#2c6fbb")
box(4, 58, 40, 22, "DIM_EXPERIENCE", ["PK experience_key", "pro_years_band (L1)", "pro_years      (L2)", "sort_order"], "#2c6fbb")
box(106, 58, 40, 20, "DIM_DEMOGRAPHIC", ["PK demographic_key", "age_group", "gender"], "#2c6fbb")
# bridges + dimensions via bridge
box(4, 4, 44, 20, "BRIDGE_RESPONSE_TECHNOLOGY", ["FK response_key", "FK technology_key", "usage_type Have/Want"], "#27996b")
box(102, 4, 44, 20, "BRIDGE_RESPONSE_DEVTYPE", ["FK response_key", "FK devtype_key"], "#27996b")
box(55, 4, 40, 18, "DIM_TECHNOLOGY | DIM_DEVTYPE", ["technology_name, category", "devtype"], "#8e44ad")

# connections (edge to edge)
link((44, 100), (52, 90))          # country
link((75, 100), (75, 96))          # education
link((106, 100), (98, 90))         # work
link((44, 68), (52, 68))           # experience
link((106, 68), (98, 68))          # demographic
link((48, 22), (58, 34), "#27996b", True)    # bridge tech -> fact
link((102, 22), (92, 34), "#27996b", True)   # bridge dev -> fact
link((48, 12), (55, 12), "#8e44ad", True)    # bridge tech -> dim tech
link((102, 12), (95, 12), "#8e44ad", True)   # bridge dev -> dim devtype
ax.set_title("DevScope Data Warehouse - Star Schema (Dimensional Model)", fontsize=14, fontweight="bold")
plt.savefig(OUT, dpi=140, bbox_inches="tight")
