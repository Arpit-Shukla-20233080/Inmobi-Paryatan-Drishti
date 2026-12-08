# Working together

Use `main` as the stable baseline after the first publication. Start each change from current `main` on a short-lived branch. Amit uses `feat/frontend-<purpose>`. Arpit uses `feat/backend-<purpose>`. Keep each pull request small enough to review and test by feature.

| Owner | Review scope |
| --- | --- |
| Amit · @amitkumar908 | `frontend/`, including feature UI, shared API client, package lock, component and browser tests. |
| Arpit · @Arpit-Shukla-20233080 | `backend/` and backend operational `scripts/`, including services, migrations, adapters and evidence workflows. |
| Both | The HTTP contract, shared setup and fixtures, cross-layer changes, root documentation and deployment configuration. |

1. Describe the user-visible change, affected routes and how to reproduce it. Link the applicable [API contract](docs/API_CONTRACT.md) section.
2. Keep feature-specific hooks and components in their product folder. Use `services/api.js` for transport and envelope handling. Put backend domain decisions in services, SQL access in repositories when reusable and external messaging in `app/channels/`.
3. Prefer additive API fields and maintain support for existing callers and saved data. Agree on shared changes before either side relies on them. Include both owners on a PR that changes the contract, setup, or shared fixture semantics. Where work spans two PRs, merge the compatible backend addition first.
4. Run the affected side's checks and record the command, result and any unavailable fixture or service. Run the real disposable V2 browser check when a change crosses the API boundary. Include the review date and evidence ID when reporting a dated discrepancy.
5. Configure repository write access for both handles when the GitHub repository exists. Then add ownership rules, enable review requirements on `main`, and verify that both owners can be requested for shared changes.

Keep credentials in local environment variables or an ignored `.env`. Keep raw datasets, model caches, databases, logs and transfer bundles outside commits. [Run and test commands](README.md) · [Verification and fixture setup](docs/BACKEND_INTELLIGENCE_VERIFICATION.md)
