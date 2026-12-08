# Original evidence explorer

`/evidence/:evidenceId` resolves the evidence ID at the selected review date. It displays the immutable document ID, version, filename, source type and effective date, association, and original one-based data-row or page number. The CSV table uses the backend's original fields and values. It highlights the original status and date columns when the applicable role supports them. Source values are rendered as React text.

The viewer uses PDF.js 5.4.296. Vite bundles the local module worker and serves PDF.js CMaps, font data, ICC profiles and WASM from local assets during development and in production build output. The frontend requests bytes from the approved numeric document content endpoint via the existing client, validates the media type and renders a single cited page. The worker parses the downloaded bytes without accessing an external document location. The viewer supports previous and next page, an exact return to the cited page, zoom adjustments, fit width, fit page and reset. Closing or changing documents cancels the pending request or render and destroys the PDF.js loading task. [PDF.js display API](https://mozilla.github.io/pdf.js/api/draft/module-pdfjsLib.html)

The viewer uses canvas with PDF annotations and XFA disabled and does not create a scripting surface. Embedded links are not followed. Runtime evidence restrictions stay at the backend content and metadata endpoints. No filesystem path or arbitrary URL enters the viewer. Invalid identities, inaccessible sources, historical cutoff failures, unsupported media and invalid pages receive explicit feedback.

The quotation panel verifies the citation role's source span against the exact page text from the backend. It displays that verified passage beside the canvas and offers the original extracted page text. The available extracted spans have no validated PDF coordinates. The implementation therefore has no visual rectangle or in-page highlight. The evidence tab pairs the original register row and original inspection page alongside the applicable deterministic conclusion.

The existing source endpoint excludes evidence beyond the selected historical cutoff. The explorer explains when a later review date is required to see that document for reference. The page controls retain the cited one-based ordinal separately from the currently displayed page, so a quotation stays scoped to its source even while an officer browses another page.

[Native browser verification and screenshot index](PROJECT_INTELLIGENCE_UI.md)

