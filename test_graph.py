"""Registry graph checks. No git or network traffic."""
import json
import unittest
from itertools import product

from catalog import INDEX, ROOT, accepts, check_active, check_dependencies, current_revisions, read, validate


class Inventory(unittest.TestCase):
    def test_engine_rebuild_supersedes_the_original_without_changing_compatibility(self):
        pins = [pin for pin in read(INDEX) if (pin["id"], pin["version"]) == ("javascript", "2.2.2")]
        pins.sort(key=lambda pin: pin["revision"])
        self.assertEqual([p["revision"] for p in pins], list(range(1, len(pins) + 1)))
        self.assertGreaterEqual(len(pins), 2)
        first, latest = (json.loads(p["manifest"]) for p in (pins[0], pins[-1]))
        for key in ("api", "compatibility", "session_protocol", "platforms"):
            self.assertEqual(first[key], latest[key])
        self.assertNotEqual(first["files"], latest["files"])
        self.assertEqual(current_revisions(pins[::-1]), [latest])

    def test_lyrics_are_independent_and_opt_in(self):
        items = read(INDEX)
        retired = read(ROOT / "retired.json")
        check_active(items, retired)
        current = {i["id"]: json.loads(i["manifest"]) for i in sorted(
            items, key=lambda i: (tuple(map(int, i["version"].split("."))), i["revision"]))}
        self.assertFalse({"aggregate-lyrics", "netease-music"} & current.keys())
        for name, domain in (("netease-lyrics", "music.163.com"), ("lrclib", "lrclib.net")):
            m = current[name]
            self.assertEqual(m["kind"], "js-provider")
            self.assertEqual(m["requires"], [{"capability": "javascript", "version": ">=2.2.2"}])
            self.assertEqual(m["compatibility"], {"host": ">=2.2.2"})
            self.assertTrue(accepts(m["requires"][0]["version"], current["javascript"]["version"]))
            self.assertFalse(accepts(m["compatibility"]["host"], "2.2.1"))
            self.assertEqual(m["domains"], [domain])
            self.assertEqual(len(m["sources"]), 1)
            self.assertEqual("lyrics.supplement" in m["sources"][0]["capabilities"], name == "netease-lyrics")
        self.assertNotIn("domains", current["cloudmusic"])
        self.assertEqual(current["cloudmusic"]["kind"], "lyrics")
        self.assertTrue(accepts(current["javascript"]["compatibility"]["host"], "2.1.0"))
        invalid = current["netease-lyrics"]
        invalid["sources"][0]["outputs"] = ["line"]
        with self.assertRaisesRegex(ValueError, "translation output"):
            validate(invalid)

    def test_withdrawn_and_fixture_ids_stay_out(self):
        for name in ("netease-music", "mock-music", "qa-timed", "domain-example", "aggregate-lyrics"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "cannot be listed"):
                check_active([{"id": name}], read(ROOT / "retired.json"))


def plugin(key, version="1.0.0", **features):
    return dict(id=key, version=version, kind="js-ui", **features)


class Dependencies(unittest.TestCase):
    def test_only_latest_revision_can_satisfy_an_edge(self):
        def pin(m, revision):
            return dict(id=m["id"], version=m["version"], revision=revision, manifest=json.dumps(m))

        a = plugin("a", depends={"b": "^1.0.0"})
        revoked = plugin("b", conflicts={"a": "^1.0.0"})
        store = [pin(a, 1), pin(revoked, 2), pin(plugin("b"), 1), pin(plugin("b","2.0.0"), 1)]
        with self.assertRaisesRegex(ValueError, "a@"):
            check_dependencies(current_revisions(store))

    def test_semver_matches_host(self):
        for rule, yes, no in (
            ("^0.0.1", "0.0.1", "0.0.2"),
            ("^0.3.0", "0.3.9", "0.4.0"),
            ("1.2.0", "1.9.0", "2.0.0"),
            ("~1.2.0", "1.2.4", "1.3.0"),
            (">=1.2.0, <2.0.0", "1.2.0", "2.0.0"),
            (">1.2.0, <=2.0.0", "2.0.0", "1.2.0"),
        ):
            self.assertTrue(accepts(rule, yes))
            self.assertFalse(accepts(rule, no))

    def test_multiversion_diamond_needs_one_common_version(self):
        root = plugin("root", depends={"a": "^1.0.0", "b": "^1.0.0"})
        a = plugin("a", depends={"d": "<2.0.0"})
        b = plugin("b", depends={"d": ">=2.0.0"})
        options = [a, b, plugin("d"), plugin("d", "2.0.0")]
        check_dependencies(options)
        with self.assertRaisesRegex(ValueError, "root"):
            check_dependencies([root, *options])
        check_dependencies([root, *options, plugin("b", "1.1.0", depends={"d": "^1.0.0"})])

    def test_missing_cycle_conflict_and_host_boundaries(self):
        a = plugin("a", depends={"b": "^1.0.0"}, compatibility={"host": ">=2.1.0"})
        for b in [plugin("c"), plugin("b", depends={"a": "^1.0.0"}),
                  plugin("b", conflicts={"a": ">=1.0.0"}),
                  plugin("b", compatibility={"host": "<2.1.0"})]:
            with self.subTest(b=b), self.assertRaisesRegex(ValueError, "a@"):
                check_dependencies([a, b])
        check_dependencies([a, plugin("b", conflicts={"a": ">=2.0.0"})])

    def test_pinned_ids_and_alternative_capabilities_agree_with_enumeration(self):
        # A requires a provider via its capability and B via a named edge.
        # B and provider P need the same engine. A may rule out provider Q.
        # Enumerate the small universe independently of the registry solver.
        ranges = {">=1.0.0": {1, 2}, "^1.0.0": {1}, ">=2.0.0": {2}}
        for b_range, p_range, a_range, forbid_q in product(ranges, ranges, ranges, (False, True)):
            root = plugin("a", depends={"b": "^1.0.0"},
                          requires=[{"capability": "lyrics", "version": a_range}])
            if forbid_q:
                root["conflicts"] = {"q": ">=1.0.0"}
            store = [
                root, plugin("b", depends={"engine": b_range}),
                dict(plugin("p", depends={"engine": p_range}), kind="js-provider"),
                dict(plugin("q", "2.0.0"), kind="lyrics"),
                plugin("engine"), plugin("engine", "2.0.0"),
            ]
            possible = any(
                engine in ranges[b_range] and (
                    (1 in ranges[a_range] and engine in ranges[p_range])
                    or (2 in ranges[a_range] and not forbid_q)
                )
                for engine in (1, 2)
            )
            for pins in (store, store[::-1]):
                with self.subTest(b=b_range, p=p_range, a=a_range, forbid=forbid_q):
                    if possible:
                        check_dependencies(pins)
                    else:
                        with self.assertRaisesRegex(ValueError, "a@"):
                            check_dependencies(pins)

    def test_capabilities_do_not_bootstrap_themselves(self):
        n = plugin("a", requires=[dict(capability="js-ui", version="^1.0.0")])
        with self.assertRaisesRegex(ValueError, "a@"):
            check_dependencies([n])
        check_dependencies([n, plugin("b")])


if __name__ == "__main__":
    unittest.main()
