// Minimal deck.gl + Mapbox heatmap focused on full-page map.
(() => {
  const MAPBOX_TOKEN =
    (typeof window !== "undefined" && window.MAPBOX_TOKEN) || "";

  const STYLE_WITH_TOKEN = "mapbox://styles/mapbox/dark-v11";
  const STYLE_FALLBACK = "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json";

  if (!MAPBOX_TOKEN) {
    console.info("Mapbox token missing: using open basemap fallback.");
    mapboxgl.accessToken = "no-token";
  } else {
    mapboxgl.accessToken = MAPBOX_TOKEN;
  }

  const map = new mapboxgl.Map({
    container: "map",
    style: MAPBOX_TOKEN ? STYLE_WITH_TOKEN : STYLE_FALLBACK,
    center: [121.0, 14.6],
    zoom: 10,
  });
  map.addControl(new mapboxgl.NavigationControl(), "top-right");

  const overlay = new deck.MapboxOverlay({
    interleaved: true,
    layers: [],
  });
  map.addControl(overlay);

  const radiusInput = document.getElementById("radius");
  const intensityInput = document.getElementById("intensity");
  const radiusValue = document.getElementById("radius-value");
  const intensityValue = document.getElementById("intensity-value");
  const datasetSelect = document.getElementById("dataset");

  radiusInput.addEventListener("input", () => {
    radiusValue.textContent = radiusInput.value;
    renderLayers();
  });
  intensityInput.addEventListener("input", () => {
    intensityValue.textContent = intensityInput.value;
    renderLayers();
  });
  datasetSelect.addEventListener("change", loadData);

  let points = [];
  let polygons = [];

  async function loadData() {
    const url = datasetSelect.value;
    const resp = await fetch(url);
    const payload = await resp.json();
    if (Array.isArray(payload)) {
      points = payload;
      polygons = [];
    } else {
      points = payload.points || [];
      polygons = payload.polygons || [];
    }
    renderLayers();
  }

  function renderLayers() {
    if (!points.length && !polygons.length) return;
    const radiusPixels = Number(radiusInput.value);
    const intensity = Number(intensityInput.value);

    const heatmap = new deck.HeatmapLayer({
      id: "heat",
      data: points,
      getPosition: (d) => [d.lon, d.lat],
      getWeight: (d) => d.score || 1,
      radiusPixels,
      intensity,
      threshold: 0.05,
    });

    const polygonLayer =
      polygons.length > 0
        ? new deck.PolygonLayer({
            id: "poly",
            data: polygons,
            getPolygon: (d) => d.coordinates,
            getFillColor: [66, 133, 244, 76], // Google blue with alpha
            stroked: true,
            getLineColor: [66, 133, 244],
            lineWidthMinPixels: 1,
            extruded: false,
          })
        : null;

    overlay.setProps({ layers: [heatmap, polygonLayer].filter(Boolean) });
  }

  loadData();
})();
