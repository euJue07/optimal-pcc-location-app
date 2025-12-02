# 🏥 Optimal PCC Location App

An interactive geospatial application for exploring and identifying strong candidate locations for
**Primary Care Clinics (PCCs)**. Built with **Streamlit**, **Mapbox**, and **Pydeck**, this tool
enables real‑time score recomputation, visualization, and geospatial analysis for healthcare
network planning.

---

## 🚀 Overview

The Optimal PCC Location App calculates and visualizes accessibility‑driven scores across the
Philippines based on:

- Population density  
- Proximity to key Points of Interest (POIs)  
- Weighted health‑service factors (Category → POI)  
- Road access and surrounding infrastructure  

Users can tune weightings through an intuitive sidebar, recompute scores, and interactively explore
the highest‑potential PCC sites.

---

## ✨ Features

### 🔵 Interactive Geospatial Visualization
- Concave‑hull polygon contours (Mapbox/pydeck), with active polygon highlight
- Mapbox basemap (light) with OSM fallback when no token is set
- Optional overlays for nearby POIs (from `data/raw/poi/*`) and roads (`data/raw/accessibility/ops_road.parquet`)

### 🧮 Dynamic Score Recalculation
- User‑adjustable category and POI sliders (step 5)
- Automatic weight normalization
- Re-scoring of all geospatial points on the fly

### 🗺 Data‑Driven Exploration
- Toggle thresholds to visualize how sensitive a city is to various factors
- Identify clusters of opportunity areas
- Select regions/provinces/cities to filter the dataset
- Nearby POI pins (multiselect below the map; defaults to all) with category-based colors
- Road overlay (toggle below the map) with hover showing road name/class

---

## 📦 Folder Structure

```
optimal-pcc-location-app/
│
├── streamlit_app.py             # Main entry for the Streamlit UI
├── app/                         # Modular code package
│   ├── config.py                # Constants & environment config
│   ├── data_loader.py           # Data access & validation
│   ├── hulls.py                 # Concave hull generation
│   ├── layout.py                # Sidebar + UI helpers
│   ├── maps.py                  # Pydeck/Leafmap rendering utilities
│   └── scoring.py               # Weight normalization, score calculations
│
├── data/
│   ├── processed/               # Preferred location for checked-in processed data
│   └── raw/                     # Local/raw inputs (fallback lookup; git-ignored)
├── webapp/                      # Minimal standalone (non-Streamlit) map experience
│   ├── index.html               # Fullscreen map UI (Mapbox + deck.gl)
│   ├── app.js                   # Heatmap logic + controls
│   ├── styles.css               # Full-viewport layout
│   └── data/sample_points.json  # Demo dataset
│
└── notebook/
    └── Heatmap_Visualization.ipynb
```

---

## 🏁 Quick Start

### 1. Environment Setup

Python **3.10+** recommended.

macOS / Linux:

```
python3 -m venv .venv
source .venv/bin/activate
```

Windows (PowerShell):

```
python -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
```

Install dependencies:

```
pip install -r requirements.txt
```

### 2. Launch the App

```
streamlit run streamlit_app.py
```

### Alternative: Pure HTML/JS Map (no Streamlit)

```
# Generate env.js from your .env (expects MAPBOX_API_KEY/MAPBOX_TOKEN in repo root .env)
node webapp/make-env.js

# Serve the webapp directory locally
cd webapp && python3 -m http.server 8000
# then open http://localhost:8000
```

The generator reads `MAPBOX_API_KEY` / `MAPBOX_TOKEN` from `../.env` or your shell env and writes
`webapp/env.js` for the browser.

### 3. Mapbox Token (optional but recommended)

Add `MAPBOX_API_KEY=<your_token>` (or `MAPBOX_ACCESS_TOKEN`) to a local `.env`. Without it,
the app falls back to OpenStreetMap tiles.

---

## 🗂 Data Requirements

The app loads processed model inputs from:

- `model_data_transformed.parquet`  
  *(falls back to `model_data.parquet` if missing)*

- `category_weight.csv`
- `poi_weight.csv`
- Optional overlays:
  - POI catalogs under `data/raw/poi/*.csv` (per brand/type)
  - Road geometries under `data/raw/accessibility/ops_road.parquet`

The app searches `data/processed/` first, then `data/raw/` for these files.

Expected columns include:

- `Latitude`, `Longitude`
- Category_POI columns (aligned with weight tables)

Raw or sensitive data should be kept under:

```
data/raw/   (git-ignored)
```

---

## 🧭 Using the App

### 1. Adjust Weights
Use the sidebar sliders (step 5) to tune:

- **Category weights** (e.g., Demographics, Mall density, Road access)
- **POI sub-weights** under each category

Weights are automatically normalized.

### 2. Visualize Score Contours
The map displays:

- **Stacked concave‑hull polygons**, smoothed via buffer
- Higher score → deeper polygon layers
- Darker regions = convergence of strong factors

### 3. Explore Top Locations & Overlays

- Filter by Region/Province/City
- Browse polygons with Prev/Next below the map
- Below the map: multiselect “POIs to show” (defaults to all), plus optional road overlay toggle and class filter
- Hover roads for name/class; POI pins for details

---

## 🛠 Development Notes

### Code Organization (Best Practice)
To keep `streamlit_app.py` maintainable:

- Move logic into `app/` modules:
  - `scoring.py` for score logic
  - `hulls.py` for concave hull + smoothing
  - `maps.py` for Pydeck layers
  - `data_loader.py` for all file I/O
  - `layout.py` for UI helpers

### Configuration
- Store Mapbox tokens and secrets in `.env` (git‑ignored)
- Import settings through `app/config.py`

### Notebooks → Production Flow
- Keep experimental work in `notebook/`
- Migrate stable routines into `app/`

### Testing
Use `pytest` with fixtures under `tests/fixtures/` for:

- Weight normalization  
- Score computation  
- Hull generation  
- Polygon smoothing  

---

## 🗺 Roadmap

- [ ] Add Google‑style blue gradient for polygon contours  
- [ ] Add toggle between “Heatmap” and “Contour” modes  
- [ ] Move entire app architecture into modular `app/` directory  
- [ ] Add caching for geospatial operations  
- [ ] Add unit tests for hull smoothing  
- [ ] Add ability to overlay clinics, hospitals, or custom POIs  

---

## 📄 License

MIT License (optional — add your own if preferred)

---

## 👤 Author

Developed by **Juedi Myro D. Eugenio**  
Maxicare PCC Insights & Machine Learning Team  
