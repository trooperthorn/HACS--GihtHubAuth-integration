# TOFIX — Security & Product Issues

Planned list of issues identified while designing the custom store sources /
private repository support (see `docs/custom-store-sources.md`). Items marked
**[existing]** are present in current `main`; items marked **[design]** must be
handled as part of the new feature work.

## Difficulty index

Scale: **XS** = under half a day · **S** = half to one day · **M** = 1–3 days ·
**L** = 3–7 days · **XL** = more than a week. Estimates assume one developer
familiar with this codebase and include tests.

| ID | Issue | Difficulty | Why |
| --- | --- | --- | --- |
| S1 | Manifest-derived path components are not contained | S | Validate `domain`, `filename` and `persistent_directory` as single path components, contain every joined path under its root, add traversal tests |
| S2 | Diagnostics redaction | XS | Extend one tuple in `diagnostics.py:80` + test |
| S3 | Credential scoping / redirects | M | New `utils/auth.py`, host-matching rules, redirect handling, tests |
| S4 | No tokens in URLs/logs | S | Audit call sites, sanitize error strings, add a regression test |
| S5 | Source-list trust mitigations | M | Schema + size limits, ref pinning, import warnings; spans importer design |
| S6 | Plaintext credentials docs | XS | Documentation only |
| S7 | No credential echo in APIs | S | Keep secrets out of exported data; tests asserting absence |
| S8 | Password selector UX | S | Options-flow selector + keep-existing-secret handling |
| P1 | Options flow wipes options | XS | Merge with existing options on save + test |
| P2 | Private repos end-to-end | L | PAT flow, auth on all download paths, release-asset/zipball API switch, many tests |
| P3 | Startup purge vs imports | M | New persisted `source` field, purge logic, migration of stored data |
| P4 | AppDaemon auto-enable (was: silent gating) | S | Enable category during import when a source lists appdaemon entries; log other skips |
| P5 | Per-token rate limiting | L | Rework global disable into per-credential tracking; touches queue + status handling |
| P6 | Repair issues for auth failures | M | New repair flows wired to source/repo auth errors |
| P7 | Default-store / removed-list collisions | S | Precedence checks in importer + removed-list guard |
| P8 | Dead code in config flow | XS | Delete unused inner coroutine |
| P9 | Fork redirects (self-update, docs) | S | **In progress** — code redirect done on branch; remaining: fork release + branch cleanup |
| SEC1 | Release integrity verification (sign/checksum) | L | Publish + verify digests/signatures on release assets; the core defensive change (`RED-TEAM.md` §7) |
| SEC2 | Default version pinning + explicit diffable updates | M | Default to installed ref; require user action w/ changelog to move versions |
| SEC3 | Provenance score (stable signals) | M | Signals 1,2,4,6,7,8,10 from `docs/risk-scoring.md`; needs UI surface + "provenance ≠ safety" wording |
| SEC4 | Identity-assurance signal (signed commits/attested releases) — **[PoC]** | M | Signal 5, reframed: MFA is not externally measurable and is going universal; measure signing instead |
| SEC8 | Drop-in release-attestation Action for maintainers | M | Publish reusable workflow using keyless Sigstore/OIDC attestation; ~5 lines, no key mgmt; verified at download |
| SEC5 | Score weight calibration — **[PoC]** | L | Label a good/bad corpus, tune weights; until done the number is indicative only |
| SEC6 | Static-analysis scan at install — **[PoC]** | L | AST scanner (§3); must clear false-positive + false-confidence bar or be cut |
| SEC7 | Tiered-trust UI (default/custom/source) | S | Visibly distinguish provenance tiers at install/update |

Rough total: the feature-critical path (P2 → S3 → P3 → importer with S5/P4/P7)
is on the order of 2–3 weeks; the standalone XS/S fixes are a few days combined.
The security-hardening track (SEC1 → SEC2 → SEC3, then the [PoC] items) is a
separate multi-week effort; **SEC1 is the highest-value single change** and
gates an honest high provenance score.

### Proof-of-Concept items

These are **unproven** and must be prototyped and validated before being relied
on or shipped as user-facing guarantees — do not treat their estimates as
delivery commitments:

- **SEC4** — account/2FA provenance signal: prove it adds signal without being
  trivially gamed or too noisy.
- **SEC5** — score-weight calibration: requires a labelled corpus; weights in
  `docs/risk-scoring.md` are a starting point, not calibrated values.
- **SEC6** — install-time static analysis: must establish an acceptable
  false-positive rate on the existing default store, decide on-device vs.
  server-side, and confirm it does not manufacture false confidence
  (`docs/risk-scoring.md` §3). **Cut if the PoC fails these.**

## Security hardening (distribution trust)

Derived from the threat model in `RED-TEAM.md` and the scoring design in
`docs/risk-scoring.md`.

### SEC1. Release integrity verification — [design]
HACS performs **no signing or checksum verification** on downloaded code
(`RED-TEAM.md` §3; no `hashlib`/`sha256`/`signature` in the download path).
**Fix:** publish and verify per-asset digests (min: SHA-256 pinned in metadata;
better: Sigstore/cosign or maintainer GPG). Highest-value change; gates SEC3's
"Strong provenance" band.

### SEC2. Default version pinning + explicit updates — [design]
Installs track "latest". The recurring tasks only refresh metadata (every 6
hours from the data server for default-store repositories, every 48 hours from
GitHub for downloaded custom repositories, `base.py:620-628` and
`base.py:994-1032`); they never download or install. The new release is then
offered by the update entity, and one click, or an automation that calls
`update.install`, installs it with no diff or changelog shown, so a hijacked
release reaches every user who accepts a routine-looking update. **Fix:**
default to the installed ref; require explicit, changelog-diffed user action to
move versions.

### SEC3. Provenance score (stable signals) — [design]
Today HACS only *lists* repos and runs metadata/hygiene checks — and those run
only in the publisher's CI (`validate/manager.py:52`, `repositories/base.py:876`
gate on `system.action`), never on the user's machine, and never inspect code.
**Fix:** compute the provenance score from the stable signals in
`docs/risk-scoring.md` (pinning, release-vs-HEAD, default-store, maintenance,
popularity, license, removed-list) and surface it at install and before update.
**Must** carry the "provenance ≠ safety" framing (`docs/risk-scoring.md` §0).

### SEC4. Identity-assurance signal — **[PoC]**
Signal 5, **reframed.** MFA status is not exposed by GitHub's public API for
arbitrary users and is going universal under GitHub's mandate, so "does the
maintainer have MFA" is neither measurable nor discriminating. Instead measure
cryptographic assurance on the artifact: signed commits/tags
(`verification.verified`) and signed/attested releases (SEC8). Display the low
end as "Unsigned / low identity assurance" — never a pejorative about the person
(`docs/risk-scoring.md` §1 notes). Prototype for false-positive/noise behaviour.

### SEC8. Drop-in release-attestation Action — [design]
The mechanism that lets owners earn SEC1/SEC4 with ~5 lines and **no key
management**: a HACS-published reusable workflow / snippet using GitHub's
keyless build-provenance attestation (Sigstore + OIDC). Owner adds it to their
release workflow; HACS verifies the attestation at download. Owners who do
nothing keep working and simply score lower — satisfies "no significant changes
required." Also credit already-signed repos for free via `verification.verified`.
See `docs/risk-scoring.md` §2a Tier B.

### SEC5. Score weight calibration — **[PoC]**
Weights in `docs/risk-scoring.md` are uncalibrated. Requires a labelled corpus
of good/bad repositories. Until done, present bands + per-signal breakdown, not a
precise number.

### SEC6. Install-time static analysis — **[PoC]**
The only proposed feature that makes HACS actually read package contents. AST
scan for `eval`/`exec`/`subprocess`/`socket`/obfuscated blobs, advisory only,
never a silent block (`docs/risk-scoring.md` §3). **Defeatable by design** —
raises the bar against lazy payloads, not a malware gate. Prototype must clear
false-positive rate on the current default store, settle on-device vs.
server-side, and confirm it does not induce false confidence. **Cut if it
fails these.**

### SEC7. Tiered-trust UI — [design]
Default-store, custom-repository, and custom-source-list repos carry very
different curation but look identical today. **Fix:** visibly distinguish the
tiers at install and update time.

## Security

### S1. Manifest-derived path components are not contained [existing]
Values that a repository supplies about itself are joined into filesystem paths
without any check, and `utils/validate.py` accepts any string for them:
- the integration `domain` from `manifest.json` becomes
  `custom_components/<domain>` (`repositories/integration.py:37-53`). Every
  update copies that directory to the temporary directory and then removes it
  with `shutil.rmtree` (`utils/backup.py:66-70`, called from
  `repositories/base.py:972-974`), and uninstall removes it
  (`repositories/base.py:783-847`);
- `persistent_directory` from `hacs.json` is joined onto that directory and
  handed to the same copy-then-delete backup (`repositories/base.py:957-970`);
- `filename` from `hacs.json` names the temporary archive
  (`repositories/base.py:591`, `:681`) and, for templates, the file that
  uninstall removes.

`is_safe` in `utils/path.py` only compares the literal path with the category
root directories, so a value containing `..` passes it. Because the domain and
`hacs.json` are re-read from the latest release on every metadata refresh, a
later release can change these values after a harmless version was installed,
and the next update or uninstall then deletes a directory outside
`custom_components`, up to the whole configuration directory. This is not
zip-slip: CPython's `zipfile.ZipFile.extractall` already strips `..` and
absolute member names (`repositories/base.py:596-598`, `:686-703`). The
problem is that the extraction, backup and removal targets themselves are
manifest-derived. Additional store sources raise the risk because they widen
who can supply a manifest.
**Fix:** reject `/`, `\`, `..`, `.`, empty and absolute values for `filename`,
`persistent_directory` and `domain`, both at schema level (`utils/validate.py`)
and when the values are read at runtime. Then resolve every path built from
them and require it to sit under its expected root (`custom_components/`, the
integration directory, the temporary directory, `custom_templates/`) before
anything is written, copied or deleted. Port the upstream zip-extraction branch
(`frenck/harden-release-zip-extraction`) only as defence in depth.
**Status:** implemented. `utils/path.py` provides `is_safe_path_component` and
`contained_path`; the hacs.json, manifest.json and data-server integration
schemas use them; the integration domain is checked when it is read from the
manifest and when it is restored from storage; and the archive, persistent
directory, integration directory and single-file uninstall paths are built
with `contained_path`. Regression tests live in
`tests/repositories/test_manifest_path_containment.py`,
`tests/utils/test_path_component.py` and
`tests/utils/test_validate_path_fields.py`. A nested `persistent_directory`
such as `data/cache` is now refused as well. This is a deliberate divergence
from upstream: the HACS publishing docs describe the key as a relative path
inside the integration directory, so a third-party repository that uses a
nested value will fail action validation, and installing or updating it
stops with an error before the backup copies or deletes anything. Supporting
nested values would need a per-segment check (each segment a safe component)
in front of the existing containment check, which can be added if a real
repository needs it.

### S2. Diagnostics redaction only covers the key `token` — [existing, worsens with design]
`diagnostics.py:80` redacts only `("token",)`. The new `store_sources[].password`,
`repository_credentials`, and any `username` fields would be exported in
plaintext in diagnostics dumps that users routinely attach to public GitHub
issues. **Fix:** extend the redaction tuple to include `password`, `username`,
`store_sources`, and `repository_credentials` before the feature lands.

### S3. Credential-forwarding across hosts / redirects — [design]
Auth headers must be scoped to the host they belong to. Risks:
- A per-repo GitHub credential must never be attached to a request to a
  different host (e.g., a source list hosted elsewhere, or a `hacs.json`
  pointing at a foreign download URL).
- HTTP redirects: ensure the client does not re-send `Authorization` on a
  cross-origin redirect (verify aiohttp behavior for the versions HA pins;
  do not rely on it silently).
**Fix:** the planned `utils/auth.py` helper must key credentials by host +
repository and the download wrapper must disable auth on cross-host redirects.

### S4. Tokens must never appear in URLs or logs — [design]
`async_download_file` logs every URL at DEBUG (`base.py:686`) and embeds the URL
in exception text (`base.py:719-721`), which surfaces in issue reports. All
credentials must travel in headers only; never construct
`https://user:pass@host/...` URLs. **Fix:** add a lint/test guard and keep the
error messages URL-only.

### S5. Store source files are remote code-installation instructions — [design]
A compromised or malicious source list can point at repositories whose code,
once a user installs or updates them, runs as arbitrary Python inside Home
Assistant. That is the same trust level as custom repositories, but batched,
and the list is refreshed automatically every 6 hours, so new entries and new
versions show up as install and update offers without anyone reviewing them.
The refresh itself installs nothing; the risk is that one routine-looking click
does. Mitigations to implement:
- admin-only configuration (options flow is already admin-gated; keep the
  extended `hacs/repositories/add` fields behind `@websocket_api.require_admin`);
- support and document `ref` pinning in the source format so entries can be
  locked to a tag/sha;
- log an explicit warning listing newly imported repositories on each refresh;
- enforce a size limit and strict voluptuous schema when parsing the file.

### S6. Credentials at rest are plaintext in `.storage` — [accepted risk, document]
Config entry options live unencrypted in `.storage/core.config_entries`; this is
standard HA practice (the existing HACS OAuth token is stored the same way), but
the docs must tell users to use least-privilege fine-grained PATs (read-only,
selected repos) rather than account passwords or classic tokens with broad
scope.

### S7. Websocket/API responses must not echo credentials — [design]
`hacs/repositories/list` serializes repository data to the frontend
(`websocket/repositories.py`). Whatever structure carries per-repo credentials
must never be part of exported repository data (`utils/data.py`
`EXPORTED_REPOSITORY_DATA`) or any websocket payload. **Fix:** keep credentials
exclusively in config entry options, referenced at request time.

### S8. Password field UX — [design]
The options flow must use a password-type selector so credentials are masked in
the UI, and reuse the stored value when the field is left unchanged (never
render the current secret back into the form).

## Product / Correctness

### P1. Options flow replaces the whole options dict — [existing, blocks design]
`HacsOptionsFlowHandler.async_step_user` saves with
`async_create_entry(data={**user_input, "experimental": True})`
(`config_flow.py:210`) — it discards any option key not present in the submitted
form. Once `store_sources` / `repository_credentials` live in options, saving
the basic options form would silently wipe them. **Fix:** merge with
`self.config_entry.options` on save.

### P2. Private repositories unsupported end-to-end — [existing, prerequisite]
Two independent gaps (see `docs/custom-store-sources.md` §3.5):
- The device-flow OAuth token is requested without `repo` scope, so the GitHub
  API cannot see private repositories.
- All content downloads (`raw.githubusercontent.com`, release assets, archives)
  are performed unauthenticated; private repos 404 even with a valid token.

### P3. Startup purge removes imported repositories — [existing behavior, blocks design]
`base.py:885-895` unregisters non-default, non-installed repositories at
startup. Source-imported repos must carry a persisted `source` marker (added to
`EXPORTED_REPOSITORY_DATA`) and the purge must skip repos whose source is still
configured — otherwise every restart empties the imported store until the next
refresh.

### P4. Silent category gating — [existing behavior, affects design]
Entries for categories that are disabled at runtime (`python_script` without the
component, `theme` without frontend themes — `base.py:775-793`) are skipped and
must be logged clearly, or admins will report "my list entry never shows up"
with no clue why.
**Resolved direction for AppDaemon:** when a configured store source lists
`appdaemon` entries, the importer auto-enables the category
(`enable_hacs_category(HacsCategory.APPDAEMON)`) instead of skipping — see
`docs/custom-store-sources.md` §3.4.

### P5. Rate-limit handling is global, tokens are per-credential — [existing behavior]
A GitHub rate-limit disables all of HACS
(`disable_hacs(HacsDisabledReason.RATE_LIMIT)`), but with per-repo/per-source
tokens the limits are per-credential. One exhausted PAT should not take down
the default store. **Fix:** scope rate-limit handling per token, or at minimum
exclude credentialed sources from the global disable decision.

### P6. Auth failures should trigger repairs, not hard disable — [design]
A 401/403 on a source or individual repository should raise a HA repair issue
pointing at the Configure dialog. `HacsDisabledReason.INVALID_TOKEN` (which
starts reauth and disables HACS, `base.py:405-409`) must stay reserved for the
primary GitHub token.

### P7. Name collisions with the default store and removed-list — [design]
- An entry also present in `data-v2.hacs.xyz` must not be double-registered;
  default store wins, log and skip.
- The upstream `removed` list (`base.py:952`) matches by full name; verify a
  private/custom repo can't be knocked out by a same-named entry there.

### P8. Dead code in config flow activation — [existing, cosmetic]
`config_flow.py:84-88`: `_wait_for_activation`'s `finally` block defines an
inner `_progress()` coroutine that is never invoked. Harmless with the current
`progress_task` mechanism, but should be removed for clarity.

### P9. Fork housekeeping — [existing, in progress]
- ~~The update entity and docs links point at upstream.~~ Done on this branch:
  the self-repository is now the `SELF_REPOSITORY` constant (`const.py`) used by
  self-registration (`base.py`), the update/device entity (`entity.py`), post-
  install reload logic (`repositories/integration.py`), stored-data restore
  (`utils/data.py`), system health (`system_health.py`), and
  `manifest.json`'s documentation/issue tracker links. Tests keep using the
  recorded upstream fixtures via an autouse conftest override.
- Remaining: the fork has tags but no GitHub *Releases* (forks don't copy
  them) — the update entity cannot offer a new version until a release is
  published on this repository. Publish releases here going forward.
- Validation deep-links (`validate/*.py` `more_info`) still point at
  hacs.xyz publisher documentation on purpose — those pages don't exist in
  this repository; redirect them only if equivalent docs are added here.
- `main` vs `master` both exist on the remote; pick one default to avoid
  confusion.
