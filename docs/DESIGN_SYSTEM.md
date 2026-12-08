# Design system

The command-centre shell uses a 240 px navy rail, white service and date header, and a responsive light workspace. The rail collapses at desktop widths and gives way to a keyboard-accessible dialog on tablet and phone. On small screens map details stack beneath the map. System typography, visible keyboard focus and restrained borders keep the interface readable offline.

| Token | Value |
| --- | --- |
| Sidebar / selected navigation | `#102B35` / `#24505B` |
| Teal / mint | `#0F766E` / `#67D8BE` |
| Background / surface / border | `#F1F5F9` / `#FFFFFF` / `#E2E8F0` |
| Text / secondary text | `#12343E` / `#536779` |
| Hidden risk / other handover risk | `#DC2626` / `#D97706` |
| Resolution / insufficient evidence / processing | `#15803D` / `#64748B` / `#2563EB` |

The local SVG mark combines a location pin and a check mark. UI components cover buttons, cards, page and section headings, indicators, metrics, native filters, tooltip, tabs, tables, paging, progress, feedback, dialog, drawer, breadcrumbs and evidence reference metadata. Semantic badges display a label and icon. Original register status, derived monitoring, blocker lifecycle and freshness remain separate categories. Financial anomalies use a purple label. An absent or unknown status uses a neutral style.

Keyboard access includes a skip link, labeled form controls, focus rings, active route announcements, native modal focus restoration and an accessible alternative to map interactions. Motion respects the reduced-motion setting. Source references display plain text and stable evidence IDs.

Phase 16 adds interactive KPI cards with a selected treatment, accessible grouped map markers, a compact priority column and responsive budget and decision charts. Each chart has a numerical value list. The sidebar scrolls independently when its links exceed available height. [Dashboard](DASHBOARD.md)
