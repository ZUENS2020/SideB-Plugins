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
        "cloudmusic", "lrclib", "aggregate-lyrics",
    }
    mounts = {"folder-mount", "favorites-first"}
    ui = {"night-mode", "quick-controls"}
    catalog.require(set(packages) in (expected, expected | mounts, expected | mounts | ui),
                    "unexpected official release")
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


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("commit")
    cli.add_argument("source")
    cli.add_argument("--repo", type=Path, default=Path("../SideB-Official-Plugins"))
    args = cli.parse_args()

    def read(path):
        return subprocess.check_output(["git", "-C", args.repo, "show", f"{args.commit}:{path}"])

    items = collect(args.commit, args.source, read)
    with Path("candidate.json").open("xb") as out:
        out.write(catalog.encode(items))
