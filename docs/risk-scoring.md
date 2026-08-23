# Risk / Provenance Scoring — Design (draft)

Status: draft specification for this fork. Companion to `RED-TEAM.md` (the threat
model) and `docs/custom-store-sources.md` (the store-source feature).

Several parts of this design are **unproven** and are labelled **[PoC]** — they
must be prototyped and validated before being relied on or shipped as
user-facing guarantees. Items labelled **[stable]** rest on data HACS already
has and carry low technical risk.

---

## 0. The one rule that must not be broken

**This is a *provenance* score, not a *safety* score.** A HACS integration is
arbitrary Python imported into the Home Assistant process with no sandbox
(`RED-TEAM.md` §1–§3). Nothing this score measures can prove the code is safe to
run. The score measures *how much we know about where the code came from and how
it is maintained* — a proxy for trustworthiness, not a verdict on behaviour.

Every surface that shows the score MUST say so. A green badge on unsandboxed RCE
that users read as "safe" is worse than no badge at all — it manufactures false
confidence. Wording guidance: **"Provenance: High — we know a lot about where
this came from. This is not a guarantee the code is safe."** Never "Safe",
"Verified safe", "Trusted", or a bare shield icon.

### Why HA's add-on rating does not port directly

Home Assistant's add-on security rating (1–6) scores *declared permissions*
(`host_network`, `privileged`, `docker_api`, `full_access`, `apparmor`,
`auth_api`, …). It is meaningful because add-ons run in **Docker containers with
enforced isolation** — the declaration maps to a boundary the platform actually
enforces. HACS content has **no permission manifest and no isolation**, so a
capability-style score would describe a boundary that does not exist. We
therefore score provenance signals instead, and we are explicit that it is a
different, weaker thing.

---

## 1. Signals

All signals below are available from data HACS already fetches (GitHub API via
`self.githubapi`, store metadata via `data_client.py`, config entry options)
unless marked otherwise.

| # | Signal | Direction | Weight (draft) | Source | Maturity |
| --- | --- | --- | --- | --- | --- |
| 1 | Version pinned to a tag/sha vs. floating "latest" | pinned ↑ | 20 | config / repo data | [stable] |
| 2 | Installs a tagged **release** vs. default-branch HEAD | release ↑ | 10 | repo data | [stable] |
| 3 | Release asset is **signed / checksummed** and verified | verified ↑ | 25 | proposed (see `TOFIX.md` integrity item) | [PoC] |
| 4 | Repo is in the **default store** vs. custom repo vs. custom source-list | default ↑ | 10 | `repositories.is_default` | [stable] |
| 5 | Maintainer/org account age & 2FA & org-owned | older/2FA/org ↑ | 10 | GitHub API | [PoC] |
| 6 | Maintenance recency (last commit / release age) | recent ↑ | 8 | repo data | [stable] |
| 7 | Popularity (stars, forks, install count) | higher ↑ | 5 | store data | [stable] |
| 8 | OSI-approved license present | present ↑ | 2 | existing validator (`validate/license.py`) | [stable] |
| 9 | Static-analysis flags on the code | flags ↓ | −(up to 30) | new scanner (§3) | [PoC] |
| 10 | Repository archived / in `removed` list | yes ↓ | −(disqualify) | `base.py` removed/critical | [stable] |

Weights are a **starting point, not calibrated.** Calibrating them against a
labelled corpus of known-good and known-bad repositories is itself a **[PoC]**
task; until then the numeric score is indicative only and the UI should lean on
the band (§2) plus the individual signal breakdown rather than the raw number.

### Signal notes / caveats
- **Signals 5 & 7 are gameable.** Account age and stars can be farmed
  (`RED-TEAM.md` §5 scenario 2). They are weak positive evidence only; they must
  never dominate the score. Cap their combined contribution.
- **Signal 1 is the most honest single lever** and the cheapest to implement —
  pinning is fully under the user's control and directly reduces the
  auto-update-hijack risk.
- **Signal 3 is the real security boundary.** It is the only signal that speaks
  to authenticity of the bytes, and it does not exist yet — it depends on the
  integrity-verification work. Until integrity exists, this signal is always
  "unverified" and the ceiling of an honest score is correspondingly low.

---

## 2. Score model

- Compute a 0–100 provenance score = clamp(sum of signal contributions).
- Map to four bands for display (numbers are pre-calibration):
  - **Unknown / Caution** (0–39): custom repo, floating version, unsigned,
    little history.
  - **Basic** (40–64): default store or pinned, licensed, maintained.
  - **Good** (65–84): pinned release, active maintainer, popular, no scan flags.
  - **Strong provenance** (85–100): all of the above **and** verified integrity
    (signal 3). Unreachable until integrity verification ships — by design.
- Always show the **per-signal breakdown**, not just the band. "Why this score"
  is more useful and more honest than the number.
- Recompute at: registration, each store refresh, and **before every update**
  (an update can change the maintainer story or trip the scanner).

---

## 3. Optional static analysis at install [PoC]

A lightweight static scan is the only proposed feature that makes HACS actually
*look at* package contents (today it does not — `RED-TEAM.md` §"Does HACS inspect
packages"). It is explicitly **defeatable** by a motivated attacker (obfuscation,
staged payloads, download-at-runtime), so it is framed as raising the bar
against lazy/opportunistic payloads, **not** as a malware gate.

**[PoC] scope to prototype and validate before shipping:**
- Parse downloaded Python with the `ast` module (no execution) and flag:
  `eval`, `exec`, `compile`, `__import__`, `os.system`, `subprocess.*`,
  `socket`, direct writes outside the target dir, base64/hex blobs decoded then
  `exec`'d, network calls to hosts not declared in the manifest.
- Flag frontend/JS resources that fetch from external origins.
- Produce findings as **advisory signals feeding signal 9**, shown to the user;
  never silently block.

**Open questions the PoC must answer (do not ship until answered):**
- False-positive rate on the existing default store (legitimate integrations use
  `subprocess`, `socket`, etc. constantly — what's the real base rate?).
- Where does it run? On-device scanning costs CPU/memory on constrained hosts
  (RPi); server-side pre-scan reintroduces central-trust concerns.
- Can it be kept meaningful without becoming a maintenance treadmill of
  attacker-vs-rule cat-and-mouse?
- Does presenting scan results *increase* false confidence when they come back
  clean? (Ties back to §0.)

If the PoC shows an unacceptable false-positive rate or false-confidence effect,
**this feature should be cut**, and the score should rely on provenance signals
only.

---

## 4. Relationship to the other work

- **Integrity verification + default pinning** (from `RED-TEAM.md` §7 and the new
  `TOFIX.md` items) are prerequisites for an honest high score. The score is a
  *label*; integrity is the *lock*. Ship the lock first, or clearly cap the
  score until it exists.
- **Custom store sources / custom repos** (`docs/custom-store-sources.md`) are
  the lowest-provenance path and must be scored accordingly (signal 4), with the
  source-list URL itself treated as root-shell-level trust.
- Scores must appear at **install and before update**, not just in a details
  pane, or the silent 48-hour auto-update (`base.py:623`) bypasses them.

---

## 5. Honest limitations (must be documented in-product)

1. Provenance ≠ safety (§0). Unsandboxed code can do anything regardless of
   score.
2. Popularity/age signals are gameable.
3. Static analysis is advisory and defeatable.
4. Weights are uncalibrated until the [PoC] calibration work is done.
5. A high score can itself cause harm by inducing false confidence — the wording
   rules in §0 are part of the security design, not cosmetics.
