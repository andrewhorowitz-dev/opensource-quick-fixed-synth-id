# Fixed Provenance

**Design of record — private repository. This repo is NOT open source, by design.**
It holds the anchor registry and the tagging tooling for Andrew's published web
assets. The registry is operational data: publishing it would defeat the system
it records. Keep this repo private.

---

## 1. The concept

Fixed Provenance answers one question: *if this page (or a copy of it) turns up
somewhere else, can we prove which published version it came from?*

Every time a publishable web asset is published or republished, a script runs
at publish time and:

1. **Computes** a unique set of *anchor word-combinations* for that exact
   version of that asset.
2. **Tags** the asset — the anchors are embedded in the asset's text, at
   places where they read naturally.
3. **Registers** the anchor set in a private registry, alongside the asset id,
   the version label, and the publish timestamp.
4. **Verifies** later: given any suspect text, search it for registered anchor
   sets. A match traces the copy to the exact version it came from.

The anchors themselves ride in the published assets, hiding in plain sight.
Everything that would let someone enumerate or strip them — the registry, the
wordlists, the seed material — stays private. Nothing about this system is
disclosed on any public page.

## 2. How this differs from AI text watermarking

Statistical AI watermarking works *inside a generator*: while text is being
produced, the model's word choices are nudged — probability scores for
candidate next words are biased so the finished text carries a statistical
signature. Detection is likewise statistical, needs a long enough text, and
needs the scorer. The signature is dynamic: it emerges from many small choices,
and it is never written down anywhere.

Fixed Provenance is the deliberate opposite on every axis:

| | Dynamic AI watermarking | Fixed Provenance |
| :--- | :--- | :--- |
| When applied | During generation | At publish time, in CI |
| Mechanism | Probability scoring nudges word choices | A script computes a fixed anchor set per version |
| Engine required | A scoring engine, maintained | None — a small stdlib script |
| Record | None (signature is emergent) | Explicit private registry entry per version |
| Detection | Statistical test against the scorer | Literal search for the recorded anchor phrases |
| Granularity | "Probably from model X" | "From asset A, version V, published at T" |

No scoring engine is maintained. The anchor set for a version is **fixed**:
computed once, recorded once, and reproducible from its seed so the same
version always yields the same set — while a different version yields a
different set.

## 3. The layering: one base system, several layers on top

Fixed Provenance is the **base system** — the foundation: per-version anchor
computation, publish-time tagging, a private registry, and search-based
verification. Applications of it are layers built on that foundation:

- **The prompt layer — Prompt Provenance.** The first application of the fixed
  system, live since Oct 30, 2026. It applies the same idea to *prompts*:
  public copyable prompts carry fixed fingerprint sentences with rare word
  pairings, and a periodic watch searches for those phrases to detect copies
  resurfacing. Prompt Provenance is a layer/flavor of Fixed Provenance, not a
  separate system. Its registry and watch live with the existing fleet tooling
  and are **not** moved or modified by this repo; this repo is the private home
  of the base design and of the layers that come after the prompt layer.
- **The web-asset layer — this repo's tooling.** `tools/tag_release.py`
  generalizes the foundation to published web assets (pages, site builds),
  adding the one thing the prompt layer does not need: *recomputation per
  publish*. Each republication of an asset is a new version with its own
  anchor set, so a resurfaced copy names not just the asset but the release
  it was taken from.

Future layers (documents, packages, other publishable artifacts) would follow
the same pattern: same foundation, new surface, own registry section.

## 4. The publish-time CI flow

```
compute ──► tag ──► register ──► verify
```

1. **Compute.** The tagger derives an anchor set deterministically from
   `asset_id + version + seed_counter`, seeded through SHA-256 into a PRNG
   that draws word combinations from a private wordlist
   (`tools/wordlist.txt`). Deterministic means: re-running the tagger for the
   same version reproduces the same set — the registry can always be
   re-derived and audited. A new version changes the seed material, so it
   produces a different set.
2. **Tag.** The anchors are embedded in the asset. In this v1 the mechanism
   is deliberately simple and honest: the asset source carries placeholder
   tokens (`{{FP_ANCHOR_1}}`, `{{FP_ANCHOR_2}}`, …) at spots a human or a
   generator has chosen *because the phrase reads naturally there* — inside a
   sentence the anchor completes, in alt text, in a caption. The script only
   substitutes; it does not pretend it can judge naturalness. Placement is a
   human/generator discipline; substitution is the script's job.
3. **Register.** Before a set is accepted, it is checked against every prior
   registry entry. If any anchor collides with an earlier version's anchors,
   the seed counter advances and the set is recomputed, until the set is
   unique across the registry. The accepted entry is appended to
   `registry/registry.json`:

   ```json
   {
     "asset_id": "quillsend-site",
     "version": "2026-12-06",
     "published_at": "2026-12-06T13:30:00Z",
     "git_sha": "abc123…",
     "anchors": ["…", "…", "…", "…"],
     "seed_counter": 0
   }
   ```

   Re-tagging an already-registered `asset_id + version` is idempotent: the
   recorded set is reused and no duplicate entry is written.
4. **Verify.** `tag_release.py verify --file suspect.txt` searches the text
   for every registered anchor and reports, per version, how many of its
   anchors are present — flagging a *full match* when a version's complete
   set is found. One stray phrase can be coincidence (see §6); a full set
   is a provenance proof.

`.github/workflows/tag-on-publish.yml` is a template showing how a publishing
repo would hook steps 1–3 into CI and commit the registry update back. It is
a template to copy and adapt, not a live workflow in this repo.

## 5. Anchor rules

- **Natural, always.** Anchors are ordinary word combinations that make sense
  where they live. Never forced nonsense, never invented words, never
  zero-width or invisible text. If a combination would read strangely in the
  spot available, the spot is wrong, not the rule.
- **Version-unique.** No anchor may repeat across versions in the registry;
  collisions advance the seed until the set is clean. This is what makes a
  match identify a *version*, not just an asset.
- **Recorded, or it doesn't count.** An anchor set that is not in the registry
  proves nothing. Tagging and registering are one operation.
- **Recomputed per publish (web-asset layer).** Every republication gets a
  fresh set. The open-source case is the model: a combination of words
  already natural on the page can serve as that version's anchor — the anchor
  does not need to be exotic, it needs to be *recorded and unique in
  combination*.
- **Enough anchors to be a set.** A version carries several anchors (four by
  default). A single common phrase proves little; the joint set is the
  fingerprint.

## 6. Limits — detective, not preventive

- This system **detects and proves**; it does not prevent copying. Nothing
  stops anyone from copying an asset.
- **A determined rewrite defeats it.** Paraphrase the text thoroughly and the
  anchors are gone. The system catches copies that keep the wording — which
  is most real-world reuse — and proves provenance when they surface.
- **Coincidences exist.** Short, natural combinations can occur elsewhere by
  chance; that is exactly why verification reports match counts and only a
  full (or near-full) set is treated as proof. The prompt layer's watch has
  already seen unrelated phrase collisions in the wild; they are expected
  noise, not failures.
- **Git history is the proof mechanism.** Registry entries are committed;
  the commit history (here and in the publishing repos) is what corroborates
  that a given anchor set was recorded at the claimed time, before any copy
  surfaced.
- A quiet verification result is never proof nothing was copied — only that
  no searched text carried the anchors.

## 7. Privacy rule

- The registry, the wordlist, the seed inputs, and this design are **private**.
  This repo is private and is not open source, by design.
- The anchors are the only part that leaves: they ride inside the published
  assets, as ordinary text, hiding in plain sight.
- Nothing on any public page names, describes, or hints at this system.

## 8. Layout

```
README.md                          this design of record
tools/tag_release.py               the tagger / verifier (Python stdlib only)
tools/wordlist.txt                 private anchor word pool
registry/registry.json             the private anchor registry
.github/workflows/tag-on-publish.yml   CI template for publishing repos
tests/                             unittest suite for the tagger
```

## 9. Usage

```bash
# Tag a release: substitutes {{FP_ANCHOR_n}} placeholders, registers the set
python3 tools/tag_release.py tag \
  --asset path/to/page.html --asset-id my-site --version 2026-12-06 \
  --out path/to/page.tagged.html [--git-sha <sha>]

# Verify a suspect text against the registry
python3 tools/tag_release.py verify --file suspect.txt
```

The tool is dependency-free (Python standard library only) — a tiny,
boot-critical core is the wrong place for third-party risk, and everything
it needs (hashing, a PRNG, JSON) is in the stdlib.
