# Repository Guidelines

## Project Structure & Module Organization
- Streamlit app entry point is `streamlit_app.py`. Keep map/weight logic in small functions; move reusable pieces to a future `src/optimal_pcc_location/` package when it appears.
- Data: `data/processed/` contains the parquet features (`model_data_transformed.parquet` or `model_data.parquet`) plus weight tables (`category_weight.csv`, `poi_weight.csv`). Avoid committing new large raw files; prefer git-ignored `data/raw/` for local inputs.
- Notebooks live under `notebook/` for exploration; add a brief header explaining intent and date.
- When adding scripts for preprocessing, place them in `scripts/` with clear CLI args and docstrings. Mirror any new modules with tests under `tests/` (use `tests/fixtures/` for sample data).
- For non-Streamlit web experiments, use `webapp/` (HTML/JS) and keep Mapbox tokens in `.env` or `webapp/env.js` (git-ignored).

## Build, Test, and Development Commands
- Create a virtual environment: `python3 -m venv .venv && source .venv/bin/activate` (Windows: `.\.venv\Scripts\activate`).
- Install dependencies: `pip install -r requirements.txt`.
- Run the app: `streamlit run streamlit_app.py` from the repo root.
- When tests are added, run them via `pytest` from the root; keep a `requirements-dev.txt` or `Makefile` targets in sync with README.
- Ruff config lives in `.ruff.toml` (99-char lines, py311 target); prefer `ruff format` + `ruff check`.

## Coding Style & Naming Conventions
- Follow PEP 8 with 4-space indents and a 99-character line width; type hints and docstrings for public functions are expected.
- Naming: packages/modules and functions use `snake_case`, classes use `PascalCase`, constants use `UPPER_SNAKE_CASE`. Keep filenames descriptive (`pcc_solver.py`, `demand_loader.py`) and avoid abbreviations.
- Use Ruff or `black` if added later; prefer pure functions over implicit globals. Guard scripts with `if __name__ == "__main__":` when applicable.

## Testing Guidelines
- Write Pytest unit tests alongside each module; name files `test_*.py` and keep assertions explicit. Cover boundary cases for optimization routines and any data-cleaning steps.
- For data-dependent tests, stage small fixtures under `tests/fixtures/` and avoid network or filesystem side effects. Mark slow/integration scenarios with `@pytest.mark.slow`.
- Aim for meaningful coverage on new code; add regression tests when fixing bugs.

## Commit & Pull Request Guidelines
- Use conventional, imperative commit messages (`feat: add solver for multi-site demand`, `fix: handle empty census block set`); keep commits focused and logically grouped.
- PRs should include: a concise summary of intent, linked issue/reference, testing notes (`pytest`, `make lint`, app smoke check), and screenshots/GIFs for UI changes.
- Update README/AGENTS when workflows or commands change. Avoid committing secrets or large raw datasets; rely on `.env` (git-ignored) for local credentials and document required keys.

## Current UI conventions (Streamlit app)
- Default to Mapbox contours; weight sliders step by 5 (both category and POI). Title removed for vertical space.
- Location filters feed a polygon cache; changing location or polygon resets POI selections to “all” by default.
- POI display: “POIs to show” multiselect sits below the map; pins come from `data/raw/poi/*` and are colored by category.
- Road overlay: controls below the POI multiselect; uses `data/raw/accessibility/ops_road.parquet` (POICategory/POIName); filtered to the active polygon bbox; hover shows road name/class.
- Polygon navigation: tertiary Prev/Next buttons below the map with a centered index. Active polygon is highlighted (no centroid pin).
