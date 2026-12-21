# Screen flow

The [section 4.5 report](screenflow/report/EPS_Section_4_5_Screen_Flow.pdf) and [screen inventory](screenflow/screen_inventory.md) describe the detailed flows. Their editable sources are in [report/figures_src](screenflow/report/figures_src).

The Python generator produces the seven compact diagrams and `compact_inventory.md`. It leaves the detailed overview and inventory intact. Run these commands from this directory.

### Run
```
uv run python tools/install_drawio.py
uv run python screenflow/build.py
uv run python screenflow/render.py
uv run python tools/drawio-skill/validate.py --renders
```