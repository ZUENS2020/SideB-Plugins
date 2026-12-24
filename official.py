"""Prepare an API 2 registry from a reviewed official release commit."""
import argparse
import json
import re
import subprocess
from pathlib import Path

import catalog

REPO = "ZUENS2020/SideB-Official-Plugins"
TARGET = "windows-x86_64"


def collect(commit, source, read):
    for sha in (commit, source):
        catalog.require(re.fullmatch("[0-9a-f]{40}", sha), "full commit required")
    prefix = f"releases/{source}/"
    receipt = json.loads(read(prefix + "release.json"))
    catalog.require(receipt["source"] == source, "wrong source")
    items = []
    packages = receipt["targets"][TARGET]
    expected = {
        "lyrics", "translation", "javascript", "effects", "converter", "ncm",
        "cloudmusic", "lrclib", "netease-lyrics",
    }
    mounts = {"folder-mount", "favorites-first"}
    ui = {"night-mode", "quick-controls"}
    catalog.require(set(packages) == expected | mounts | ui, "unexpected official release")
    for key, pin in sorted(packages.items()):
        path = prefix + pin["path"]
        catalog.url(REPO, commit, path)
        item = catalog.entry(REPO, commit, path, read(path), items)
        catalog.require(item["id"] == key and item["sha256"] == pin["sha256"], key)
        m = json.loads(item["manifest"])
        if not m["kind"].startswith("js-") and m["kind"] != "provider":
            catalog.require(m.get("signature") and m["source_commit"] == source, key)
        items.append(item)
    catalog.check_dependencies([json.loads(i["manifest"]) for i in items])
    catalog.check(items)
    return items


def collect_scripts(commit, source, version, read, current, *, with_engine=False, engine_fix=False):
    """Import a provider release or an engine-only rebuild with unchanged capabilities."""
    for sha in (commit, source):
        catalog.require(re.fullmatch("[0-9a-f]{40}", sha), "full commit required")
    catalog.require(catalog.release(version), "release version required")
    items, runs = [], set()
    packages = {"netease-lyrics": "music.163.com", "lrclib": "lrclib.net"}
    suffix = ""
    if engine_fix:
        prior = [i for i in current if i["id"] == "javascript" and i["version"] == version]
        catalog.require(prior and not with_engine, "missing initial engine release")
        latest = max(prior, key=lambda i: i["revision"])
        catalog.require(latest["revision"] == len(prior), "unexpected revision gap")
        suffix = f"-r{latest['revision'] + 1}"
        packages = {"javascript": None}
    elif with_engine:
        packages = {"javascript": None, **packages}
    for name, domain in packages.items():
        folder = f"plugins/{name}/{version}{suffix}/"
        receipt = json.loads(read(folder + "build.json"))
        catalog.require(receipt["source"] == source and isinstance(receipt["run"], str)
                        and re.fullmatch("[1-9][0-9]*", receipt["run"]), name)
        runs.add(receipt["run"])
        path = folder + name + ".sbp"
        item = catalog.entry(REPO, commit, path, read(path), current + items)
        m = json.loads(item["manifest"])
        catalog.require(item["sha256"] == receipt["sha256"] and item["version"] == version, name)
        catalog.require(m["id"] == name, name)
        if name == "javascript":
            catalog.require(m["kind"] == name and m.get("signature") and m["source_commit"] == source
                            and m["platforms"] == [TARGET] and m["session_protocol"] == 1
                            and not m.get("domains"), name)
            if engine_fix:
                def contract(manifest):
                    return {k: v for k, v in manifest.items() if k not in ("source_commit", "files", "signature")}
                catalog.require(contract(m) == contract(json.loads(latest["manifest"])), "engine contract changed")
        else:
            catalog.require(m["kind"] == "js-provider" and m["domains"] == [domain]
                            and catalog.requirements(m) == {"javascript"} and len(m["sources"]) == 1, name)
            if with_engine:
                catalog.require(m.get("compatibility") == {"host": ">=" + version}
                                and m["requires"] == [{"capability": "javascript", "version": ">=" + version}],
                                "host and engine must match the coordinated release")
        items.append(item)
    catalog.require(len(runs) == 1, "mixed build receipts")
    catalog.check(current + items)
    catalog.check_dependencies(catalog.current_revisions(current + items))
    return items


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("commit")
    cli.add_argument("source")
    group = cli.add_mutually_exclusive_group()
    group.add_argument("--scripts", metavar="VERSION")
    group.add_argument("--lyrics", metavar="VERSION", help="providers and signed engine from one build")
    group.add_argument("--engine-fix", metavar="VERSION", help="next revision of a published engine")
    cli.add_argument("--repo", type=Path, default=Path("../SideB-Official-Plugins"))
    args = cli.parse_args()

    def read(path):
        return subprocess.check_output(["git", "-C", args.repo, "show", f"{args.commit}:{path}"])

    if args.scripts or args.lyrics or args.engine_fix:
        items = collect_scripts(args.commit, args.source, args.scripts or args.lyrics or args.engine_fix, read,
                                catalog.read(catalog.INDEX), with_engine=bool(args.lyrics),
                                engine_fix=bool(args.engine_fix))
    else:
        items = collect(args.commit, args.source, read)
    with Path("candidate.json").open("xb") as out:
        out.write(catalog.encode(items))
