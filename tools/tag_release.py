#!/usr/bin/env python3
"""Fixed Provenance — publish-time anchor tagger and verifier.

Fixed Provenance is a method for proving which published version a copy of
a document or page came from. This script is its reference tool. At publish
time it:

  1. computes a unique set of anchor word-combinations for one version of
     one asset (deterministic from asset id + version + seed counter),
  2. embeds ("tags") the anchors into the asset by substituting
     {{FP_ANCHOR_n}} placeholders the author placed where the phrases read
     naturally,
  3. records the set in the operator's registry, advancing the seed
     counter until the set collides with no prior entry.

Later, `verify` searches a suspect text for registered anchor sets and
reports which version's anchors it carries.

The registry is OPERATOR DATA: it is yours, it is private, and it never
lives in this repository. By default the tool reads and writes it at
$FIXED_PROVENANCE_REGISTRY, or ~/.fixed-provenance/registry.json when the
variable is unset; --registry overrides the path for a single run. The
repo ships only registry/registry.example.json, a schema example with a
clearly fake entry.

Detective, not preventive: a determined rewrite defeats the anchors.
Standard library only, by design.

Usage:
  tag_release.py tag    --asset page.html --asset-id my-site \
                        --version 2026-12-06 [--out page.tagged.html] \
                        [--git-sha <sha>] [--registry PATH] [--wordlist PATH]
  tag_release.py verify --file suspect.txt [--registry PATH]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ANCHORS_PER_VERSION = 4
WORDS_PER_ANCHOR = 3
PLACEHOLDER_RE = re.compile(r"\{\{FP_ANCHOR_(\d+)\}\}")

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_WORDLIST = REPO_ROOT / "tools" / "wordlist.txt"

REGISTRY_ENV_VAR = "FIXED_PROVENANCE_REGISTRY"


def default_registry_path() -> Path:
    """Where the operator's live registry lives, absent an override.

    $FIXED_PROVENANCE_REGISTRY when set, else
    ~/.fixed-provenance/registry.json. Either way the path is OUTSIDE this
    repository: a live registry is private operator data and must never be
    committed here.
    """
    env = os.environ.get(REGISTRY_ENV_VAR)
    if env:
        return Path(env).expanduser()
    return Path.home() / ".fixed-provenance" / "registry.json"


def resolve_registry_path(explicit=None) -> Path:
    """An explicit --registry path wins; otherwise the default location."""
    if explicit:
        return Path(explicit)
    return default_registry_path()


# ---------------------------------------------------------------- wordlist

def load_wordlist(path) -> list[str]:
    """Load the anchor word pool: one word per line, # comments allowed."""
    words: list[str] = []
    seen: set[str] = set()
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        word = line.strip().lower()
        if word and not word.startswith("#") and word not in seen:
            seen.add(word)
            words.append(word)
    if len(words) < WORDS_PER_ANCHOR:
        raise ValueError(f"wordlist {path} has too few words ({len(words)})")
    return words


# ------------------------------------------------------- anchor computation

def compute_anchors(asset_id: str, version: str, seed_counter: int,
                    wordlist: list[str],
                    count: int = ANCHORS_PER_VERSION) -> list[str]:
    """Deterministically derive the anchor set for one asset version.

    The seed material is "asset_id|version|seed_counter", hashed with
    SHA-256 and fed to a PRNG that samples word combinations from the
    wordlist. Same inputs -> same set, always; different version (or a
    different seed counter) -> a different set.
    """
    material = f"{asset_id}|{version}|{seed_counter}".encode("utf-8")
    seed_int = int.from_bytes(hashlib.sha256(material).digest()[:8], "big")
    rng = random.Random(seed_int)
    anchors: list[str] = []
    used: set[str] = set()
    while len(anchors) < count:
        phrase = " ".join(rng.sample(wordlist, WORDS_PER_ANCHOR))
        if phrase not in used:
            used.add(phrase)
            anchors.append(phrase)
    return anchors


# ---------------------------------------------------------------- registry

def load_registry(path) -> dict:
    p = Path(path)
    if not p.exists():
        return {"schema": 1, "entries": []}
    return json.loads(p.read_text(encoding="utf-8"))


def save_registry(path, registry: dict) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8")


def find_entry(registry: dict, asset_id: str, version: str):
    for entry in registry["entries"]:
        if entry["asset_id"] == asset_id and entry["version"] == version:
            return entry
    return None


def anchors_collide(anchors: list[str], registry: dict) -> bool:
    """True if any candidate anchor already appears in any prior entry."""
    candidate = set(anchors)
    return any(candidate & set(e["anchors"]) for e in registry["entries"])


def compute_unique_anchors(asset_id: str, version: str,
                           wordlist: list[str], registry: dict):
    """First (anchors, seed_counter) whose set collides with nothing prior."""
    counter = 0
    while True:
        anchors = compute_anchors(asset_id, version, counter, wordlist)
        if not anchors_collide(anchors, registry):
            return anchors, counter
        counter += 1


# ---------------------------------------------------------------- embedding

def embed_anchors(text: str, anchors: list[str]):
    """Substitute {{FP_ANCHOR_n}} placeholders with the anchor phrases.

    Returns (new_text, replaced_count). Placeholders are placed by a human
    or generator where the phrase reads naturally; this function only
    substitutes — naturalness is a placement discipline, not something a
    script can judge.
    """
    def repl(match: re.Match) -> str:
        idx = int(match.group(1))
        if 1 <= idx <= len(anchors):
            return anchors[idx - 1]
        return match.group(0)

    return PLACEHOLDER_RE.subn(repl, text)


# -------------------------------------------------------------- verification

def verify_text(text: str, registry: dict) -> list[dict]:
    """Report every registered version whose anchors appear in `text`.

    Matching is a case-insensitive literal search. Results are sorted by
    matched-anchor count, strongest first; `full_match` marks a version
    whose complete anchor set is present — the provenance proof.
    """
    haystack = text.lower()
    results = []
    for entry in registry["entries"]:
        matched = [a for a in entry["anchors"] if a.lower() in haystack]
        if matched:
            results.append({
                "asset_id": entry["asset_id"],
                "version": entry["version"],
                "matched": matched,
                "matched_count": len(matched),
                "anchor_count": len(entry["anchors"]),
                "full_match": len(matched) == len(entry["anchors"]),
            })
    results.sort(key=lambda r: (-r["matched_count"], r["asset_id"], r["version"]))
    return results


# -------------------------------------------------------------------- CLI

def cmd_tag(args) -> int:
    registry_path = resolve_registry_path(args.registry)
    registry = load_registry(registry_path)
    wordlist = load_wordlist(args.wordlist)

    existing = find_entry(registry, args.asset_id, args.version)
    if existing is not None:
        anchors = existing["anchors"]
        seed_counter = existing["seed_counter"]
        reused = True
    else:
        anchors, seed_counter = compute_unique_anchors(
            args.asset_id, args.version, wordlist, registry)
        reused = False

    asset_path = Path(args.asset)
    text = asset_path.read_text(encoding="utf-8")
    new_text, replaced = embed_anchors(text, anchors)
    if replaced == 0 and not args.allow_no_markers:
        print(
            "error: no {{FP_ANCHOR_n}} placeholders found in the asset; "
            "nothing was tagged or registered. Place markers where the "
            "anchor phrases read naturally, or pass --allow-no-markers to "
            "register the set without embedding.",
            file=sys.stderr,
        )
        return 2

    out_path = Path(args.out) if args.out else asset_path
    out_path.write_text(new_text, encoding="utf-8")

    if not reused:
        registry["entries"].append({
            "asset_id": args.asset_id,
            "version": args.version,
            "published_at": datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"),
            "git_sha": args.git_sha,
            "anchors": anchors,
            "seed_counter": seed_counter,
        })
        save_registry(registry_path, registry)

    print(json.dumps({
        "asset_id": args.asset_id,
        "version": args.version,
        "seed_counter": seed_counter,
        "anchors": anchors,
        "placeholders_replaced": replaced,
        "reused_existing_entry": reused,
        "out": str(out_path),
    }, indent=2))
    return 0


def cmd_verify(args) -> int:
    registry = load_registry(resolve_registry_path(args.registry))
    text = Path(args.file).read_text(encoding="utf-8")
    results = verify_text(text, registry)
    if not results:
        print("no match: no registered anchors found in the text")
        return 1
    for r in results:
        kind = "FULL MATCH" if r["full_match"] else "partial match"
        print(f"{kind}: {r['asset_id']} version {r['version']} "
              f"({r['matched_count']}/{r['anchor_count']} anchors)")
        for phrase in r["matched"]:
            print(f"  - {phrase}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Fixed Provenance publish-time tagger / verifier")
    sub = parser.add_subparsers(dest="command", required=True)

    p_tag = sub.add_parser("tag", help="compute, embed, and register anchors")
    p_tag.add_argument("--asset", required=True, help="asset file to tag")
    p_tag.add_argument("--asset-id", required=True)
    p_tag.add_argument("--version", required=True)
    p_tag.add_argument("--out", help="output path (default: in place)")
    p_tag.add_argument("--git-sha", default=None)
    p_tag.add_argument("--registry", default=None,
                       help="path to YOUR registry file (operator data, "
                            "kept outside this repo). Default: "
                            "$FIXED_PROVENANCE_REGISTRY or "
                            "~/.fixed-provenance/registry.json")
    p_tag.add_argument("--wordlist", default=str(DEFAULT_WORDLIST))
    p_tag.add_argument("--allow-no-markers", action="store_true",
                       help="register the set even if the asset has no "
                            "placeholders to embed into")
    p_tag.set_defaults(func=cmd_tag)

    p_verify = sub.add_parser("verify", help="search a text for registered anchors")
    p_verify.add_argument("--file", required=True)
    p_verify.add_argument("--registry", default=None,
                          help="path to YOUR registry file (operator data, "
                               "kept outside this repo). Default: "
                               "$FIXED_PROVENANCE_REGISTRY or "
                               "~/.fixed-provenance/registry.json")
    p_verify.set_defaults(func=cmd_verify)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
