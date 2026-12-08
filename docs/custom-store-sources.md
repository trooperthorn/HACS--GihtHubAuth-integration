# Custom Store Sources — Design & Base Format (v1)

Status: draft specification for this fork.

## Goals

1. Keep the original HACS data source (`https://data-v2.hacs.xyz`) untouched as the
   primary store.
2. Allow an admin to add one or more **additional store source URLs** under the
   integration's Configure (gear icon) dialog — the HACS options flow.
3. Allow **optional credentials (username / password-or-token)** per source URL and
   per individual repository.
4. Define the **base format** of a source list file and how each field maps to the
   existing HACS call surface, so the underlying connection data can be built
   without guessing.

---

## 1. Where the configuration lives

### 1.1 Options flow (gear icon)

`HacsOptionsFlowHandler` (`custom_components/hacs/config_flow.py`) is extended from a
single form into a small menu:

```
init (menu)
├── basic          → existing options (sidepanel, country, appdaemon, …)
├── add_source     → form: url (req), username (opt), password (opt)
├── edit_source    → select existing source → same form, pre-filled
├── remove_source  → multi-select of configured sources
└── repo_auth      → select a registered repository → username/password form
```

Options flows support any number of `add_source` round-trips, so "one, but more
allowed" falls out naturally.

### 1.2 Stored shape (config entry options)

```jsonc
{
  "experimental": true,
  "store_sources": [
    {
      "id": "b1f4…",                       // uuid4, stable key for etags/logs
      "url": "https://raw.githubusercontent.com/acme/ha-store/main/store.json",
      "username": "svc-hacs",              // optional
      "password": "ghp_xxxxxxxx",          // optional; PAT or password
      "enabled": true
    }
  ],
  "repository_credentials": {
    "acme/private-integration": { "username": "svc-hacs", "password": "ghp_xxxxxxxx" }
  }
}
```

Notes:

- GitHub no longer accepts real account passwords for API/raw access; the
  `password` field carries a PAT (classic `repo` scope or fine-grained). Sent as
  HTTP Basic (`username:password`) it works identically for GitHub PATs, GitLab
  deploy tokens, and Gitea, so the same model covers self-hosted forges later.
- Config entry options are stored in `.storage/core.config_entries` like every
  other HA credential (this is also where HACS already keeps its OAuth token).
- `repository_credentials` is keyed by `full_name_lower`; it applies to repos
  added through the custom-repository dialog as well as source-list repos.

---

## 2. Base format of a store source file (v1)

A source URL must return a JSON document:

```jsonc
{
  "version": 1,
  "name": "ACME Internal Store",            // optional, used in logs/UI
  "auth": {                                  // optional list-level default auth
    "username": "svc-hacs",
    "password": "ghp_xxxxxxxx"
  },
  "repositories": {
    "integration":   [ "acme/thing-a", { "repository": "acme/thing-b", "ref": "v2.1.0" } ],
    "theme":         [ "acme/corporate-theme" ],
    "template":      [ "acme/jinja-helpers" ],
    "python_script": [ "acme/scripts" ],
    "plugin":        [ "acme/dashboard-card" ],   // Lovelace/dashboard resources
    "appdaemon":     [ "acme/appdaemon-apps" ]    // only if AppDaemon option enabled
  }
}
```

Entry forms:

| Form | Meaning |
| --- | --- |
| `"owner/repo"` | shorthand, defaults apply |
| `{"repository": "owner/repo"}` | object form, required key |
| `+ "ref": "<tag/branch/sha>"` | optional pin passed straight to registration |
| `+ "auth": {"username": …, "password": …}` | optional per-entry override |

Category keys are the values of `HacsCategory` (`custom_components/hacs/enums.py:14`).
Unknown categories are logged and skipped, so a v1 reader tolerates future keys
(e.g. an `"addon"` section forwarded to the Supervisor is a later, separate feature).

### Credential resolution order (first match wins)

1. `repository_credentials["owner/repo"]` (options flow, per-repo)
2. entry-level `auth` in the source file
3. file-level `auth` in the source file
4. `store_sources[n]` username/password (credentials of the source that listed it)
5. HACS's own GitHub OAuth/PAT token
6. unauthenticated

---

## 3. Mapping to the existing HACS call surface

This is the "underlying connection data" — every network touchpoint the feature
uses, and what must be passed where. File/line references are to this repo.

### 3.1 Fetching the source file

- Call: `HacsBase.async_download_file(url, headers=…)` — `base.py:669`.
  It already accepts arbitrary `headers`; nothing to change here.
- Header to inject: `Authorization: Basic base64(username:password)`, built by a
  new helper `utils/auth.py::auth_headers(full_name_or_url) -> dict | None`
  implementing the resolution order above.
- Validation: new voluptuous schema `VALIDATE_STORE_SOURCE_V1` in
  `utils/validate.py`, same pattern as `VALIDATE_FETCHED_V2_REPO_DATA`.
- Caching: reuse the `If-None-Match`/etag pattern from
  `HacsDataClient._do_request` (`data_client.py:34`), keyed by source `id`.

### 3.2 Registering each entry

- Call: `HacsBase.async_register_repository(repository_full_name, category,
  ref=…)` — `base.py:517`. This is the same path the custom-repository dialog
  uses (`websocket/repositories.py`, command `hacs/repositories/add`), so all
  existing validation (`hacs.json`, archived/renamed handling) applies.
- GitHub API traffic inside registration goes through `self.githubapi`
  (aiogithubapi) which authenticates with the config-entry token. For repos with
  their own credentials, registration constructs a scoped `GitHubAPI` client
  with that token instead (aiogithubapi accepts a token per client instance).

### 3.3 Keeping imported repos alive

- `Startup` purges non-default, non-installed repos
  (`base.py:885-895`, "Unregister stale custom repository"). Imported repos are
  therefore either marked via `repositories.mark_default()` (`base.py:272`) or —
  cleaner — a new `repository.data.source: str | None` field (the source `id`)
  is added to `EXPORTED_REPOSITORY_DATA` (`utils/data.py:25`) and the purge is
  taught to skip repos whose source is still configured. The second option also
  enables clean removal: delete a source → its non-installed repos unregister.

### 3.4 Refresh cycle

- Hook `async_import_store_sources()` into:
  - `startup_tasks` (`base.py:599`) — after the stale purge, before queue
    processing;
  - the existing 6-hour interval alongside
    `async_get_all_category_repositories` (`base.py:627-631`).
- Category gating: entries whose category is not in `common.categories`
  (`set_active_categories`, `base.py:775`) are logged at INFO and skipped —
  e.g. `python_script` when the component isn't loaded.
  **Exception — AppDaemon:** when a configured source lists `appdaemon`
  entries, the importer calls
  `enable_hacs_category(HacsCategory.APPDAEMON)` (`base.py:417`) before
  registering them, so a source listing AppDaemon apps makes the category
  appear automatically without the gear-icon checkbox. The checkbox remains
  as a manual override for the upstream store's AppDaemon section.

### 3.5 Content downloads (the private-repo prerequisite)

Every download call must carry the resolved auth headers; today they are all
unauthenticated:

| Call site | URL shape | Change |
| --- | --- | --- |
| `repositories/base.py:1378` (`get_documentation`) | `raw.githubusercontent.com/{repo}/{ref}/{file}` | pass `headers=auth_headers(repo)` |
| `repositories/base.py:1407` (`get_hacs_json`) | same | same |
| `repositories/integration.py:241` (manifest fetch) | same | same |
| `repositories/base.py:562` via `utils/url.py:17` (release asset) | `github.com/{repo}/releases/download/…` | private repos: switch to the asset API URL (`api.github.com/repos/{repo}/releases/assets/{id}`) with `Accept: application/octet-stream` + auth header; public repos keep the browser URL |
| zip/tarball archive downloads (`utils/url.py::github_archive`) | `github.com/{repo}/archive/…` | private repos: `api.github.com/repos/{repo}/zipball/{ref}` + auth header |

`async_download_file` itself needs no change — every call site simply supplies
`headers`.

### 3.6 Frontend / websocket surface

- `hacs/repositories/add` (`websocket/repositories.py:135`) gains two optional
  fields, `username` and `password`, written into
  `repository_credentials` — so per-repo credentials can also be set at add
  time, not only via the gear icon.
- No frontend fork is required for v1: sources and credentials are fully
  manageable from the options flow; the websocket extension is additive.

---

## 4. Failure behaviour

- Source unreachable / invalid JSON / schema-invalid → log ERROR once per
  refresh, keep previously imported repos (do not purge on transient failure).
- 401/403 on a source or repo → raise a HA repair issue pointing the admin at
  the gear icon (same UX as the existing reauth flow), not a hard disable of
  HACS: `disable_hacs(HacsDisabledReason.INVALID_TOKEN)` stays reserved for the
  primary GitHub token.
- Entry collides with a repo already in the default store → default store wins;
  the source entry is skipped with an INFO log.
