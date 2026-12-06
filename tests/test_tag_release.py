"""Tests for tools/tag_release.py — Fixed Provenance tagger/verifier.

Run from the repo root:  python3 -m unittest discover -s tests -v
Standard library only, like the tool itself.
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import tag_release as fp

WORDLIST_PATH = Path(__file__).resolve().parent.parent / "tools" / "wordlist.txt"
EXAMPLE_REGISTRY_PATH = (Path(__file__).resolve().parent.parent
                         / "registry" / "registry.example.json")


class AnchorComputationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wordlist = fp.load_wordlist(WORDLIST_PATH)

    def test_same_version_same_anchor_set(self):
        a = fp.compute_anchors("my-site", "2026-12-06", 0, self.wordlist)
        b = fp.compute_anchors("my-site", "2026-12-06", 0, self.wordlist)
        self.assertEqual(a, b)
        self.assertEqual(len(a), fp.ANCHORS_PER_VERSION)
        self.assertEqual(len(set(a)), len(a), "anchors within a set must differ")

    def test_different_version_different_anchor_set(self):
        a = fp.compute_anchors("my-site", "2026-12-06", 0, self.wordlist)
        b = fp.compute_anchors("my-site", "2026-12-07", 0, self.wordlist)
        self.assertNotEqual(a, b)

    def test_different_asset_different_anchor_set(self):
        a = fp.compute_anchors("my-site", "2026-12-06", 0, self.wordlist)
        b = fp.compute_anchors("other-site", "2026-12-06", 0, self.wordlist)
        self.assertNotEqual(a, b)

    def test_collision_advances_seed_counter(self):
        # Occupy the seed-0 set with a prior registry entry, then require the
        # unique-set computation to move on to seed counter 1.
        first = fp.compute_anchors("my-site", "v1", 0, self.wordlist)
        registry = {"schema": 1, "entries": [{
            "asset_id": "other-site", "version": "v0",
            "published_at": "2026-01-01T00:00:00Z", "git_sha": None,
            "anchors": first, "seed_counter": 0,
        }]}
        self.assertTrue(fp.anchors_collide(first, registry))
        anchors, counter = fp.compute_unique_anchors(
            "my-site", "v1", self.wordlist, registry)
        self.assertEqual(counter, 1)
        self.assertEqual(anchors, fp.compute_anchors("my-site", "v1", 1, self.wordlist))
        self.assertFalse(set(anchors) & set(first))


class EmbedAndVerifyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wordlist = fp.load_wordlist(WORDLIST_PATH)

    def _registry_with(self, asset_id, version):
        anchors, counter = fp.compute_unique_anchors(
            asset_id, version, self.wordlist, {"schema": 1, "entries": []})
        registry = {"schema": 1, "entries": [{
            "asset_id": asset_id, "version": version,
            "published_at": "2026-12-06T00:00:00Z", "git_sha": None,
            "anchors": anchors, "seed_counter": counter,
        }]}
        return registry, anchors

    def test_embed_replaces_placeholders(self):
        # Deliberately synthetic stand-in strings: this suite must never
        # contain a real anchor phrase from any live provenance registry.
        text = "Built around a {{FP_ANCHOR_1}} and a {{FP_ANCHOR_2}}."
        new_text, replaced = fp.embed_anchors(
            text, ["alpha bravo charlie", "delta echo foxtrot"])
        self.assertEqual(replaced, 2)
        self.assertEqual(
            new_text,
            "Built around a alpha bravo charlie and a delta echo foxtrot.")

    def test_verify_finds_tagged_version(self):
        registry, anchors = self._registry_with("my-site", "2026-12-06")
        sample = ("<p>Notes: " + "; ".join(
            f"{{{{FP_ANCHOR_{i}}}}}" for i in range(1, len(anchors) + 1))
            + ".</p>")
        tagged, replaced = fp.embed_anchors(sample, anchors)
        self.assertEqual(replaced, len(anchors))
        results = fp.verify_text(tagged, registry)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["asset_id"], "my-site")
        self.assertEqual(results[0]["version"], "2026-12-06")
        self.assertTrue(results[0]["full_match"])

    def test_verify_no_match_for_untagged_text(self):
        registry, _ = self._registry_with("my-site", "2026-12-06")
        results = fp.verify_text(
            "An ordinary page about gardening, travel, and cooking.",
            registry)
        self.assertEqual(results, [])


class RegistryPathTests(unittest.TestCase):
    """The live registry is operator data: by default it must resolve to a
    path OUTSIDE this repository — $FIXED_PROVENANCE_REGISTRY when set,
    else ~/.fixed-provenance/registry.json. An explicit path always wins."""

    def test_default_registry_uses_env_var(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = str(Path(tmp) / "my-registry.json")
            with mock.patch.dict(
                    os.environ, {fp.REGISTRY_ENV_VAR: target}):
                self.assertEqual(fp.default_registry_path(), Path(target))

    def test_default_registry_falls_back_to_home_dotdir(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"HOME": tmp}):
                os.environ.pop(fp.REGISTRY_ENV_VAR, None)
                self.assertEqual(
                    fp.default_registry_path(),
                    Path(tmp) / ".fixed-provenance" / "registry.json")

    def test_default_registry_is_outside_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"HOME": tmp}):
                os.environ.pop(fp.REGISTRY_ENV_VAR, None)
                path = fp.default_registry_path()
                self.assertFalse(
                    str(path).startswith(str(fp.REPO_ROOT)),
                    "default registry must not live inside the repo tree")

    def test_explicit_registry_path_overrides_env(self):
        with mock.patch.dict(
                os.environ, {fp.REGISTRY_ENV_VAR: "/env/registry.json"}):
            self.assertEqual(
                fp.resolve_registry_path("/explicit/registry.json"),
                Path("/explicit/registry.json"))
            self.assertEqual(fp.resolve_registry_path(None),
                             Path("/env/registry.json"))
            self.assertEqual(fp.resolve_registry_path(""),
                             Path("/env/registry.json"))


class ExampleRegistryTests(unittest.TestCase):
    """The repo ships only registry/registry.example.json: the schema plus
    one clearly fake entry. No live registry file may exist in the tree."""

    def test_example_registry_matches_schema(self):
        registry = fp.load_registry(EXAMPLE_REGISTRY_PATH)
        self.assertEqual(registry["schema"], 1)
        self.assertEqual(len(registry["entries"]), 1)
        entry = registry["entries"][0]
        for key in ("asset_id", "version", "published_at", "git_sha",
                    "anchors", "seed_counter"):
            self.assertIn(key, entry)
        self.assertIn(".invalid", entry["asset_id"],
                      "the shipped example entry must be clearly fake")

    def test_verify_against_example_registry(self):
        registry = fp.load_registry(EXAMPLE_REGISTRY_PATH)
        entry = registry["entries"][0]
        sample = "Some page text. " + " ".join(entry["anchors"]) + "."
        results = fp.verify_text(sample, registry)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["asset_id"], entry["asset_id"])
        self.assertTrue(results[0]["full_match"])

    def test_no_live_registry_file_in_repo(self):
        live = EXAMPLE_REGISTRY_PATH.parent / "registry.json"
        self.assertFalse(
            live.exists(),
            "a live registry.json must never be present in the repo tree")


if __name__ == "__main__":
    unittest.main()
