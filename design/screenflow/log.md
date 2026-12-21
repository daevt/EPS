# EPS project log

Single log for the whole project: structural designs and function descriptions, newest entries at the bottom.

## 2026-12-02 Screen-flow design (screenflow/)

### Inputs
Section 4.1 Architecture Design (BCE packages, use-case mapping, 10-state lifecycle), use-case specs (U1-U8, B1-B4, S1-S2, A1-A5, P1-P3), the draw.io guide, SD_B3_funding. The 57 sequence diagrams were not needed: the use-case specs carry the inputs, validations, pending/unknown handling and stale-state branches.

### Decisions
- Responsive, mobile-first; Admin tables become cards on small screens.
- One workspace shell for Buyer and Seller (role filter on SC-10); separate Admin shell. Merchant has no screens.
- Funding (B3) redirects to a simulated provider page (SC-15) with outcomes Success, Failed, Pending, Unknown. Return from it never creates HELD; only a P1-verified result does.
- SC-12 Escrow Detail is the hub; its actions derive from state, role and the refund-proposal and dispute overlays. Disabled actions stay visible.
- 28 screens: SC-01..05 public, SC-10..25 workspace, SC-30..36 admin.
- Flow diagrams follow the activity-diagram style (Helvetica 14 px, blue/yellow/gray); each view has its own legend.

### Layout of screenflow/
- `drawio_kit.py`: draw.io writer. `Page` holds nodes, edges, zones; edges get explicit orthogonal waypoints; `check()` flags text overflow, edges crossing nodes and labels over nodes; `validate_file()` checks XML, unique ids, edge endpoints.
- `flows.py`: node and edge definitions for SF_00 overview, SF_01 access, SF_02 escrow journey, SF_03 funding, SF_04 refund and dispute, SF_05 admin, SF_06 reconciliation.
- `wireframes.py`: widget engine (`Screen`: bar, field, radio, btn, banner, kv, card, table, cols...) and one page per key screen in WF_public, WF_user, WF_admin.
- `inventory.py`: screens, state-action matrix and message catalogue; `render()` writes `screen_inventory.md`.
- `build.py`: runs everything, writes `diagrams/`, `wireframes/`, `screen_inventory.md`, and cross-checks that every SC id in a view exists in the inventory and vice versa.

### Run
`uv run python screenflow/build.py` (standard library only).

### Verification status (superseded by the rendering entry below)
Structure and layout heuristics pass. The files were not opened in draw.io or rendered with the official renderer; check the rendered pages before inserting them in the report.

## 2026-12-02 Rendering toolchain (tools/, screenflow/render.py)

### Added
- `tools/install_drawio.py`: downloads the pinned official draw.io Desktop release (v32.7.4, Linux amd64 .deb), verifies its SHA-256, unpacks it under `tools/drawio/app/` (git-ignored). Other platforms: install draw.io Desktop and set `DRAWIO_CMD`.
- `screenflow/render.py`: renders every `.drawio` with the official CLI into `screenflow/renders/` (flow diagrams as PNG, SVG, PDF; wireframes as one PNG per page plus one PDF per file) and writes `renders/manifest.json` with the source SHA-256 of each output. Re-executes itself under `xvfb-run` on headless Linux. Finds the CLI via `DRAWIO_CMD`, `tools/drawio`, PATH, or the Windows install path.
- `tools/drawio-skill/`: project-local skill. `SKILL.md` holds the workflow, style rules and checklist; `validate.py` checks structure and, with `--renders`, that renders still match their sources.

### Notes
- The skill is a project-local equivalent, not the original `drawio-skill`: `seqlayout.py`, `repair_png.py` and `validate.py --score` were not supplied, and no sequence diagrams exist in this repo.
- Reading the real renders found two defects the layout heuristics missed: stacked labels on shared fan-out lines in SF_00 (labels removed; node text already carries the codes) and text too tight in one SF_01 notice (shortened; text-fit heuristic tightened).
- draw.io CLI page numbers are 1-based in this version.

### Run
```
uv run python tools/install_drawio.py
uv run python screenflow/build.py
uv run python screenflow/render.py
uv run python tools/drawio-skill/validate.py --renders
```

## 2026-12-02 Installer detects the platform

- `tools/install_drawio.py` now detects OS and CPU (Linux, Windows, macOS; x64, arm64) and downloads the matching pinned draw.io v32.7.4 asset, verified against the SHA-256 values in the release's `Files-SHA256-Hashes.txt`. Options: `--target`, `--dest`, `--force`.
- Formats: Linux `.deb` (unpacked, no root), Windows x64 portable `.zip`, Windows arm64 portable `.exe`, macOS `.zip` (via `ditto` or `unzip`).
- `find_exe()` locates the executable per platform; `screenflow/render.py` uses it.
- Tested here (Linux x64): full install and rendering. For the other five targets the download, checksum and executable discovery were tested into temporary folders; the binaries were not run, because this machine is Linux x64.

## 2026-12-02 Corrections after review against Section 4.1
- Inventory suggested section 4.2 for the screen flow; Section 4.1 already assigns 4.2 to Class Specification Design and 4.3 to Data Storage Design. Text now says to use the next free number.
- SC-24 listed DisputeControl under Boundary; it is a control class. Now EscrowUI only.

## 2026-12-02 Single source of screen names
- `inventory.py` now exposes `NAMES` and `sc(code, suffix="")`; `flows.py` and `wireframes.py` build every screen label, page name and page title with `sc()`. Renaming a screen in `SCREENS` changes the inventory, diagrams, wireframes, page names and render file names on the next build and render.
- `build.py` adds `name_problems()`: fails on an unknown screen ID, or on a label, page name or title that starts with a screen ID but not with the inventory name.
- SC-20 name is now "Confirm Cancellation" (modal is stated in its Area). Variant names that differed from the inventory (SC-30 Dashboard, SC-32 Dispute Review, SC-34 Audit Event List, SC-36 Retry, SC-17 Record Delivery, SC-18 Confirm Acceptance) now use the inventory name; the variant is written after it.
- `render.py` removes stale renders and manifest entries of a file before re-rendering it, so renamed pages leave no orphans.
- Not covered by design: UI copy inside wireframes (button and heading text) and use-case names in diagram titles are not screen names.
