# Roadmap

- Harden data pipeline
  - Add explicit schemas for `model_data_transformed.parquet` and weight CSVs.
  - Provide a small anonymized sample dataset for local/dev use.
- Improve app UX
  - Add presets for common weight configurations (e.g., mall-heavy, pharmacy-heavy).
  - Expose score quantile thresholds and optional basemap toggles.
  - Add per-point detail view with raw POI values and nearest key amenities.
  - Smooth camera transitions for Mapbox contours without custom components.
- Scoring & validation
  - Unit tests for weight computation and score aggregation.
  - Optional normalization layers (e.g., z-scores) and sensitivity analysis charts.
- Performance & stability
  - Cache data loads and heavy computations; add CLI to refresh processed data.
  - Handle missing POI columns gracefully with clearer in-app messages.
- Packaging & delivery
  - CI to run lint/tests and a Streamlit smoke check.
  - Add deploy docs for Streamlit Cloud or containerized hosting (Dockerfile + compose).
