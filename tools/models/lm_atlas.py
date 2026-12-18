"""Atlas layout shared by lm_tex.py and lm_build.py (fractions of the atlas, y measured downward from the top)."""
GOLD_PANEL_M = (1.70, 1.45)     # physical size of one descent-stage foil panel
HF_PANEL_M = (1.70, 0.60)
BLOCK_M = 9.6                   # generic block covers 9.6 m x 9.6 m of world planar projection
def gold_cell(k): return ((k % 4) * 0.25, (k // 4) * 0.25, 0.25, 0.25)
def hf_cell(k): return ((k % 4) * 0.25, (k // 4) * 0.125, 0.25, 0.125)
GOLD_BLOCK = (0.0, 0.5, 1.0, 0.5)
HF_BLOCK = (0.0, 0.25, 1.0, 0.75)
