# Red-Team Assessment — HACS Distribution & Trust Model

**Scope:** the HACS integration in this repository as a software *distribution
channel* for Home Assistant. This is a threat model of the delivery mechanism,
not a line-by-line code audit (implementation bugs live in `TOFIX.md`). All
claims are grounded in code in this repo.

**One-sentence thesis:** HACS installs third-party code that runs *inside the
Home Assistant process* (or is served to every dashboard browser), with **no
code signing, no checksum verification, and no default version pinning** — so
the security of every HACS user reduces to the security of a handful of GitHub
accounts, one OAuth app, and one metadata server. Most users believe they are
using an "app store"; they are actually granting persistent remote code
execution to strangers.

---

## 1. What "install" actually means

| Category | What lands on disk | When it executes | As what |
| --- | --- | --- | --- |
| Integration | Python into `custom_components/<domain>/` (`repositories/integration.py:37-53`) | next HA restart | the Home Assistant process (full host/network/secrets access) |
| Python script | Python into `python_scripts/` | on service call | HA's `python_script` sandbox (restricted, but still in-process) |
| Theme | YAML into `themes/` | on frontend load | parsed by HA |
| Dashboard/plugin | JS into `www/community/`, served at `/hacsfiles/` (`base.py:1111`) | in **every** browser that loads the dashboard | client-side JS in the HA origin (can call the HA API as the logged-in user) |
| AppDaemon | Python into `appdaemon/apps/` | by AppDaemon | the AppDaemon process |

The integration case is the sharpest: a downloaded integration is **arbitrary
Python imported into the process that holds your HA long-lived tokens, your
cloud credentials, your local network position, and root-adjacent access on
most HA OS installs.** There is no sandbox. "Install this HACS integration" is
operationally identical to "run this person's code as root on the box that
controls my house."

---

## 2. Trust boundaries (what you are actually trusting)

Every install implicitly trusts **all** of the following, with no cryptographic
link between them:

1. **The repository owner's GitHub account.** Compromise it (phishing, stolen
   token, session hijack) and every downstream HACS user pulls the attacker's
   next "release." No signing means HACS cannot tell an authentic release from
   a hijacked one.
2. **Every maintainer with push/release rights** on that repo, transitively.
3. **The HACS metadata server** (`data-v2.hacs.xyz`, `data_client.py:43`). It
   decides which repositories exist in the store, which are "removed," and which
   are "critical." See §4 — this is a remote control plane.
4. **The HACS OAuth app** (`CLIENT_ID = "395a8e669c5de9f7c6e8"`, `const.py:9`).
   Every user authenticates the same third-party app; its compromise is a
   fleet-wide token issue.
5. **GitHub's CDN and TLS**, and **Cloudflare** in front of the data server.
6. **The transport for actual bytes** — `raw.githubusercontent.com`,
   `github.com/.../releases/download`, and repo zipballs.

The critical structural fact: **there is no signature binding the code a
maintainer wrote to the bytes you execute.** `grep -ri "hashlib\|sha256\|
signature\|verify\|gpg\|sigstore"` over the integration returns nothing in the
download path. Trust is entirely transport- and account-based (TLS + "GitHub
says this account pushed it"), which means *anyone who can write to the repo, or
impersonate the server, owns the endpoint.*

---

## 3. No verification, no pinning — the core weaknesses

- **No code signing / no checksum.** `async_download_file` (`base.py:669`)
  fetches bytes over HTTPS and returns them; the zip download paths
  (`repositories/base.py:555-705`) extract them directly. Nothing compares the
  content against a maintainer-published digest. A single malicious release —
  or a MITM on a user whose TLS trust store is compromised (corporate proxy,
  rogue CA, a poisoned self-hosted mirror once custom sources exist) — is
  executed verbatim.
- **"Latest" by default.** Installs track the latest release or default-branch
  HEAD, so a *new* malicious release automatically qualifies as an update. The
  recurring refreshes only update metadata: the data server is polled every 6
  hours for default-store repositories, and downloaded custom repositories are
  re-read from GitHub every 48 hours (scheduled at `base.py:620-628`;
  `async_update_downloaded_custom_repositories` at `base.py:994-1032`). Neither
  task downloads or installs anything. What they do is make the Home Assistant
  update entity offer the new release, and accepting that offer (one click, or
  any automation that calls `update.install`) installs it with no diff,
  changelog or signature check. A hijack therefore reaches every installed user
  who accepts what looks like a routine update.
- **Manifest-derived path components are not contained.** The thing being
  installed describes where it is installed, and HACS joins those values into
  filesystem paths without checking them (`TOFIX.md` S1):
  - The integration `domain` from the repository's own `manifest.json` becomes
    `custom_components/<domain>` (`repositories/integration.py:37-53`). That
    directory is what every update backs up and replaces (`utils/backup.py:66-70`
    copies it to the temporary directory and then calls `shutil.rmtree` on it)
    and what uninstall deletes (`remove_local_directory`,
    `repositories/base.py:783-847`). The only guard, `is_safe` in
    `utils/path.py`, compares the literal string with the category root
    directories, so a domain containing `..` points above `custom_components`
    and passes. The domain is re-read from the latest release on every metadata
    refresh, so a later release can change it after the user installed a
    harmless version: the next update or uninstall then deletes whatever
    directory the new domain names, which can be the whole configuration
    directory.
  - `persistent_directory` from `hacs.json` (any string,
    `utils/validate.py:54`) is joined onto the integration directory and handed
    to the same copy-then-`rmtree` backup (`repositories/base.py:957-970`).
  - `filename` from `hacs.json` (any string, `utils/validate.py:50`) names the
    temporary archive (`repositories/base.py:591`, `:681`), so `..` writes the
    downloaded bytes outside the temporary directory. For templates it also
    names the file uninstall removes.
- **Archive member names are not the gap.** CPython's
  `zipfile.ZipFile.extractall` already strips `..`, absolute and drive
  components from member names, so a crafted archive cannot write outside the
  directory it is extracted into (`repositories/base.py:596-598`, `:686-703`).
  Classic zip-slip is therefore not the risk here; the extraction directory
  itself being chosen by the manifest, as above, is.

---

## 4. The metadata server is a remote control plane

`data-v2.hacs.xyz` is not just a directory; it can act on installed systems:

- **`removed` list** (`base.py:943-992`): for an installed repository (other
  than a `critical` entry, covered next) HACS raises a Home Assistant repair
  issue and logs a warning, but leaves the files in place. A repository that is
  not installed is only unregistered from the HACS store list. Nothing is
  deleted from disk.
- **`critical` list** (`base.py:1037-1094`): for an *installed* repo, HACS
  **force-uninstalls it and restarts Home Assistant automatically**
  (`self.hass.async_stop(100)`).

Defensively this is a genuinely good kill-switch for stopping a live malware
campaign. But red-teamed, it is also a **fleet-wide remote uninstall-and-restart
primitive** gated only by control of (or a valid TLS impersonation of) one
server. An attacker who controlled that endpoint could mass-uninstall a
competitor, or — combined with the store listing — mass-*suggest* a malicious
replacement. Users have no visibility into, or veto over, this channel. Note
also `data_client.py` performs **no schema-signed** validation of server
responses beyond shape-checking (`utils/validate.py`); authenticity again rests
on TLS alone.

---

## 5. Attack scenarios (most→least likely)

1. **Maintainer account takeover.** Attacker phishes a popular integration's
   GitHub owner, cuts a release with a payload in `__init__.py`. Within six
   hours for a default-store repository (48 hours for a custom one), the next
   metadata refresh shows it to every installed user as an ordinary update;
   everyone who accepts it, or whose automation installs updates, runs the
   payload, and new users get it on install. Impact: RCE in the
   HA process across thousands of homes. *This is the dominant real-world risk
   and has precedent across package ecosystems (npm, PyPI).*
2. **Malicious-from-day-one repo + social proof.** Attacker publishes a useful
   integration, farms stars/forum praise, gets added to the default store, then
   ships the payload in a later release once installed base is large.
3. **Typosquatting / custom-repository social engineering.** "Add this custom
   repository" instructions in a forum/Discord point at
   `attacker/looks-legit`; HACS registers and installs it with the same trust as
   anything else (`websocket/repositories.py`). No allow-list, no reputation gate.
4. **Dashboard plugin → account takeover.** A malicious Lovelace card is JS in
   the HA origin served from `/hacsfiles/` (`base.py:1111`); it can call the HA
   API as the viewing admin — create users, read secrets, install more.
5. **Supply-chain via transitive maintainers or a compromised build/release
   action** in a trusted repo.
6. **Metadata-server or TLS-trust compromise** (§4) — lower likelihood, highest
   blast radius.
7. **This fork's added surface.** The planned custom-store-source + credential
   features (`docs/custom-store-sources.md`) widen where code and archives come
   from and introduce stored credentials; see `TOFIX.md` S1–S8. A malicious or
   compromised *source list* becomes an automatically refreshed feed of
   arbitrary repositories and new versions, each of which is one accepted
   install or update away from running in the Home Assistant process. Treat the
   source-list URL with the same trust as a root shell.

---

## 6. Why the populace underestimates this

- **"App store" framing** implies vetting, sandboxing, and revocation like
  Apple/Google. HACS has a store UI but none of those guarantees by default.
- **Invisible execution.** Integrations run at restart, not at a visible
  "launch," so there is no moment where a user consciously executes code.
- **Routine update prompts** replace reviewed code with unreviewed code at the
  click of a button. The update entity shows a version number with no diff or
  provenance, so accepting it feels like housekeeping rather than running a
  stranger's new code.
- **Trust transfer.** "Home Assistant is open source and trustworthy" is
  mentally extended to "therefore HACS content is trustworthy" — but HACS
  content is third-party and unaffiliated.
- **No signing UX.** Users never see a "signed by X / unsigned" indicator, so
  the absence of authenticity guarantees is itself invisible.

---

## 7. Mitigations

### For users (operational, available today)
- Treat every HACS integration as "running this person's code as root." Install
  only from maintainers you'd extend that trust to.
- **Pin versions**, do not run automations that install every offered update,
  and read release diffs before accepting updates to popular-but-critical
  integrations.
- Run HA with least privilege where possible (network segmentation/VLAN for IoT,
  minimal cloud tokens, scoped long-lived tokens).
- Be maximally skeptical of "add this custom repository" instructions.
- Prefer fine-grained, read-only, least-scope PATs if using the private-repo
  features (this fork); never a broadly-scoped classic token.

### For this fork (design/engineering)
- **Add integrity verification.** Publish and verify a checksum/signature for
  release assets (minimum: SHA-256 pinned in metadata; better: Sigstore/
  cosign or maintainer GPG). This is the single highest-value change and
  directly closes §3.
- **Pin by default; make updates informed.** Default to the installed ref, and
  show a diff or changelog in the update prompt so that moving versions is a
  reviewed decision rather than a one-click routine.
- **Contain manifest-derived paths** (`TOFIX.md` S1) before shipping custom
  sources, because custom sources widen who can supply a manifest.
- **Harden the fork's new surface:** strict schema + size limits on source
  lists, `ref` pinning in the format, per-host credential scoping, no secrets
  in logs/diagnostics (`TOFIX.md` S2–S8), and an explicit confirmation that
  lists the repositories a source will add to the store.
- **Surface authenticity in the UI:** show signed/unsigned and pinned/floating
  state so the absence of guarantees stops being invisible.
- **Reduce single points of trust:** allow the admin to see and veto
  `removed`/`critical` actions rather than auto-uninstall+restart.

---

## 8. Bottom line

HACS is enormously useful and this assessment is not a claim that it is
malicious or negligently built — the `critical`/`removed` kill-switch shows real
security thought. But the *trust model* is "unsandboxed remote code execution
authenticated only by a GitHub account and TLS, updated by one unreviewed
click, with a central control plane." That is a legitimately large,
under-appreciated risk. The most impactful defensive improvement a fork can
make is **cryptographic integrity verification plus default version
pinning**; everything else is secondary.

_This document is a defensive threat model for the maintainers and users of this
fork. It intentionally omits exploit code or step-by-step attacker tooling._
