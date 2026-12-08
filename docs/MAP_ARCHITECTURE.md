# Offline project map

The map loads three same-origin files from `frontend/public/geo/`. It renders GeoJSON polygons and Leaflet markers directly. It requires no tile server, API key or external runtime request.

| Local asset | Source and license |
| --- | --- |
| `up-state.geojson` | geoBoundaries gbOpen India ADM1 `IND-ADM1-93758946`, DataMeet India community, 2011, [CC BY 2.5 India](https://creativecommons.org/licenses/by/2.5/in/) |
| `up-districts.geojson` | geoBoundaries gbOpen India ADM2 `IND-ADM2-76128533`, Pathways Data Pvt. Ltd. and Local Government Directory, 2021, [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) |
| `up-placements.json` | Derived from the ADM2 subset and offered under ODbL 1.0 |

Both source layers come from the pinned geoBoundaries snapshot `1c423398df24ddf6e730b116567d2181c9782778d0459c3f3b76ca2f9f12b6bc`. The preprocessing uses upstream simplified geometry without further coordinate simplification. It selects Uttar Pradesh by `IN-UP` and retains ADM2 polygons with a representative interior point in the state boundary. The resulting collection has 75 districts. The public files are the accessible derivative database. The application displays geoBoundaries, DataMeet India and Pathways Data attribution. [ADM1 metadata](https://www.geoboundaries.org/api/current/gbOpen/IND/ADM1/) · [ADM2 metadata](https://www.geoboundaries.org/api/current/gbOpen/IND/ADM2/)

The register exposes district strings. It supplies no verified project-site coordinates or street addresses. Varanasi and Ayodhya each use an interior district point from the ADM2 geometry. The older Faizabad boundary label is correlated with Ayodhya using the district administration's published identification. The display carries district-level precision and synthetic-project scope. The two Bundelkhand projects remain unmapped because the region label does not determine a district. [Ayodhya district reference](https://ayodhya.nic.in/pm-shri-jawahar-navodaya-vidyalaya-dabhasemar-ayodhya-faizabad/)

The placement contract supports `VERIFIED_SITE`, `SYNTHETIC_SITE`, `DISTRICT_LEVEL`, `REGION_LEVEL` and `UNMAPPED`. The current data uses district-level and unmapped precision. Markers group projects using the same representative point. Their tone prioritizes hidden handover risks, other handover risks, insufficient evidence and no confirmed risk. The popup retains underlying counts, while the project list presents individual categories and separately labels financial anomalies. Group tone communicates the highest applicable category present.

The map supports panning, zoom, reset to state extent, district selection and resize handling. Selection updates shared context and the adjacent keyboard-accessible project list. Selecting a project opens its Phase 15 route and stores its stable identifier. The boundary provenance and dates describe an offline geographic visualization for synthetic monitoring.

Phase 16 reuses the same licensed 75-district geometry. Boundary and list selections share one district filter and fit that district when its scope changes. Each marker shows a unique project count and a category breakdown. Related uncertainty and financial-anomaly counts remain visible even when another category sets the marker tone. The reset control restores the state view. [Dashboard interactions](DASHBOARD.md#filters-and-scope)
