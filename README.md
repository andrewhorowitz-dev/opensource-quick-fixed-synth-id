# Fixed Provenance

**An open-source tool implementing the Fixed Provenance method.**

Fixed Provenance answers one question: *if this page (or a copy of it) turns
up somewhere else, can we prove which published version it came from?* This
repository contains the method's design and its reference tool — the code,
the starter wordlist, the CI template, and the registry schema.

> **Status:** this project is currently developed in a private staging
> repository and is intended to be made public. That is safe by
> construction: **this repo contains no operator data, ever.** The tool's
> design keeps every operator's live registry — their anchor sets, their
> sightings — outside this repository, in the operator's own private
> storage. What is developed here in private is only the tool; nothing
> private can leak when the repo goes public, because nothing private is
> ever in it. See §7, *What's open / what's yours*.

---

## 1. The concept

Every time a publishable asset (a page, a document, a site build) is
published or republished, the tool runs at publish time and:

1. **Computes** a unique set of *anchor word-combinations* for that exact
   version of that asset.
2. **Tags** the asset — the anchors are embedded in the asset's text, at
   places where they read naturally.
3. **Registers** the anchor set in the operator's registry, alongside the
   asset id, the version label, and the publish timestamp, and returns an
   identifier for the version.
4. **Verifies** later: given any suspect text, search it for registered
   anchor sets. A match traces the copy to the exact version it came from.

The anchors themselves ride in the published assets, hiding in plain sight.
The registry — the record of which anchors belong to which version — stays
with the operator. Anyone can run this tool and keep their own registry;
the tracking each operator does with it is theirs alone.

## 2. How this differs from AI text watermarking

Statistical AI watermarking works *inside a generator*: while text is being
produced, the model's word choices are nudged — probability scores for
candidate next words are biased so the finished text carries a statistical
signature. Detection is likewise statistical, needs a long enough text, and
needs the scorer. The signature is dynamic: it emerges from many small
choices, and it is never written down anywhere.

Fixed Provenance is the deliberate opposite on every axis:

| | Dynamic AI watermarking | Fixed Provenance |
| :--- | :--- | :--- |
| When applied | During generation | At publish time, in CI |
| Mechanism | Probability scoring nudges word choices | A script computes a fixed anchor set per version |
| Engine required | A scoring engine, maintained | None — a small stdlib script |
| Record | None (signature is emergent) | Explicit registry entry per version (operator-held) |
| Detection | Statistical test against the scorer | Literal search for the recorded anchor phrases |
| Granularity | "Probably from model X" | "From asset A, version V, published at T" |

No scoring engine is maintained. The anchor set for a version is **fixed**:
computed once, recorded once, and reproducible from its seed so the same
version always yields the same set — while a different version yields a
different set.

## 3. The layering: one base method, several layers on top

Fixed Provenance is the **base system** — the foundation: per-version anchor
computation, publish-time tagging, a registry, and search-based
verification. Applications of it are layers built on that foundation:

- **The prompt layer — Prompt Provenance.** The author of this tool also
  runs a layer on top of the same base method that applies the idea to
  *prompts*: prompts carry fixed fingerprint phrases, so a resurfaced copy
  can be traced to the prompt it came from. Prompt Provenance is a
  layer/flavor of Fixed Provenance, not a separate system. It is described
  here by name and concept only — it is the author's own operation, run on
  his own infrastructure, and none of its data is part of this project.
- **The web-asset layer — this repo's tooling.** `tools/tag_release.py`
  generalizes the foundation to published web assets (pages, site builds),
  adding the one thing the prompt layer does not need: *recomputation per
  publish*. Each republication of an asset is a new version with its own
  anchor set, so a resurfaced copy names not just the asset but the release
  it was taken from.

Future layers (documents, packages, other publishable artifacts) would
follow the same pattern: same foundation, new surface, own registry.

## 4. The publish-time CI flow

```
compute ──► tag ──► register ──► verify
```

1. **Compute.** The tagger derives an anchor set deterministically from
   `asset_id + version + seed_counter`, seeded through SHA-256 into a PRNG
   that draws word combinations from a wordlist (a starter pool ships in
   `tools/wordlist.txt`; operators may substitute their own). Deterministic
   means: re-running the tagger for the same version reproduces the same
   set — a registry can always be re-derived and audited. A new version
   changes the seed material, so it produces a different set.
2. **Tag.** The anchors are embedded in the asset. In this v1 the mechanism
   is deliberately simple and honest: the asset source carries placeholder
   tokens (`{{FP_ANCHOR_1}}`, `{{FP_ANCHOR_2}}`, …) at spots a human or a
   generator has chosen *because the phrase reads naturally there* — inside
   a sentence the anchor completes, in alt text, in a caption. The script
   only substitutes; it does not pretend it can judge naturalness.
   Placement is a human/generator discipline; substitution is the script's
   job.
3. **Register.** Before a set is accepted, it is checked against every
   prior entry in the operator's registry. If any anchor collides with an
   earlier version's anchors, the seed counter advances and the set is
   recomputed, until the set is unique across the registry. The accepted
   entry is appended to the operator's registry file:

   ```json
   {
     "asset_id": "my-site",
     "version": "2026-12-06",
     "published_at": "2026-12-06T13:30:00Z",
     "git_sha": "abc123…",
     "anchors": ["…", "…", "…", "…"],
     "seed_counter": 0
   }
   ```

   The full schema, with a clearly fake worked example, is in
   `registry/registry.example.json`. Re-tagging an already-registered
   `asset_id + version` is idempotent: the recorded set is reused and no
   duplicate entry is written.
4. **Verify.** `tag_release.py verify --file suspect.txt` searches the text
   for every registered anchor and reports, per version, how many of its
   anchors are present — flagging a *full match* when a version's complete
   set is found. One stray phrase can be coincidence (see §6); a full set
   is a provenance proof.

`.github/workflows/tag-on-publish.yml` is a template showing how a
publishing repo would hook steps 1–3 into CI. Note what it does with the
registry: it checks out the operator's *separate private registry repo*,
registers there, and commits the update back to that private repo — the
registry never enters the publishing repo, let alone this one. It is a
template to copy and adapt, not a live workflow in this repo.

## 5. Anchor rules

- **Natural, always.** Anchors are ordinary word combinations that make
  sense where they live. Never forced nonsense, never invented words,
  never zero-width or invisible text. If a combination would read
  strangely in the spot available, the spot is wrong, not the rule.
- **Version-unique.** No anchor may repeat across versions in a registry;
  collisions advance the seed until the set is clean. This is what makes a
  match identify a *version*, not just an asset.
- **Recorded, or it doesn't count.** An anchor set that is not in the
  operator's registry proves nothing. Tagging and registering are one
  operation.
- **Recomputed per publish (web-asset layer).** Every republication gets a
  fresh set. A combination of words already natural on the page can serve
  as that version's anchor — the anchor does not need to be exotic, it
  needs to be *recorded and unique in combination*.
- **Enough anchors to be a set.** A version carries several anchors (four
  by default). A single common phrase proves little; the joint set is the
  fingerprint.

## 6. Limits — detective, not preventive

- This system **detects and proves**; it does not prevent copying. Nothing
  stops anyone from copying an asset.
- **A determined rewrite defeats it.** Paraphrase the text thoroughly and
  the anchors are gone. The system catches copies that keep the wording —
  which is most real-world reuse — and proves provenance when they
  surface.
- **Coincidences exist.** Short, natural combinations can occur elsewhere
  by chance; that is exactly why verification reports match counts and
  only a full (or near-full) set is treated as proof. Unrelated phrase
  collisions in the wild are expected noise, not failures.
- **Your registry's history is the proof mechanism.** Anchor sets are only
  as convincing as the record that they were registered when claimed.
  Keep your registry in version control — in *your own private* repo — so
  its commit history corroborates that a given set was recorded at the
  claimed time, before any copy surfaced.
- A quiet verification result is never proof nothing was copied — only
  that no searched text carried the anchors.

## 7. What's open / what's yours

This project open-sources the **tracking logic**, never anyone's tracking.

**Open (in this repo):**

- The tool itself — `tools/tag_release.py`, Python standard library only.
- The wordlist *approach*, and the shipped starter pool
  (`tools/wordlist.txt`).
- The CI template (`.github/workflows/tag-on-publish.yml`).
- The registry **schema** and a clearly fake example
  (`registry/registry.example.json`).
- This design document.

**Yours (operator data — never in this repo):**

- Your **live registry**: every anchor set you have registered, the asset
  ids and versions they belong to, and their timestamps.
- Your **anchor sets** in use, and any **sightings** — texts you have
  checked and what matched.
- Your **customized wordlist**, if you substitute your own pool. Anchor
  sets derive deterministically from the pool, so a custom pool is part of
  your private setup.
- The tagged assets themselves are published by design — the anchors ride
  in them, hiding in plain sight. It is the *record* linking anchors to
  versions that stays private.

**The design guarantee.** This separation is enforced by construction, not
by discipline alone:

- The tool never defaults to a registry inside this repo. With no
  override it reads and writes `$FIXED_PROVENANCE_REGISTRY`, or
  `~/.fixed-provenance/registry.json` when the variable is unset — both
  outside the repository. `--registry PATH` overrides per run.
- The repo ships only `registry/registry.example.json` (schema + one
  clearly fake entry). There is no live registry file in the tree.
- `.gitignore` refuses any file named `registry.json` anywhere in the
  tree, so a live registry created in the wrong place by mistake still
  cannot be committed.

That is what makes it safe for this repo to become public: an operator's
tracking can never leak through it, because an operator's tracking is
never in it.

## 8. Layout

```
README.md                            this design document
tools/tag_release.py                 the tagger / verifier (Python stdlib only)
tools/wordlist.txt                   the shipped starter anchor word pool
registry/registry.example.json       the registry SCHEMA + one fake example entry
.github/workflows/tag-on-publish.yml CI template for publishing repos
tests/                               unittest suite for the tagger
```

Your live registry is deliberately **not** in this layout — see §7.

## 9. Usage

```bash
# One-time: say where YOUR registry lives (outside this repo), or rely on
# the default ~/.fixed-provenance/registry.json
export FIXED_PROVENANCE_REGISTRY=~/my-private-store/registry.json

# Tag a release: substitutes {{FP_ANCHOR_n}} placeholders, registers the set
python3 tools/tag_release.py tag \
  --asset path/to/page.html --asset-id my-site --version 2026-12-06 \
  --out path/to/page.tagged.html [--git-sha <sha>] [--registry PATH]

# Verify a suspect text against your registry
python3 tools/tag_release.py verify --file suspect.txt [--registry PATH]
```

The tool is dependency-free (Python standard library only) — a tiny core
is the wrong place for third-party risk, and everything it needs
(hashing, a PRNG, JSON) is in the stdlib.

---

*License: TBD by the author.*
