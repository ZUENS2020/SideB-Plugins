"""Maintain the Side B registry. Only data is read from plugin authors."""
import argparse
import hashlib
import io
import json
import re
import subprocess
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
INDEX = ROOT / "index.json"
LIMIT = 32 * 1024 * 1024


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def url(repo, commit, path):
    require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,38}/[a-zA-Z0-9_.-]{1,100}", repo)
            and repo.split("/")[1] not in (".", ".."), "expected owner/repo")
    require(re.fullmatch("[0-9a-f]{40}", commit) and int(commit, 16), "full commit SHA required")
    require(len(path) <= 512 and path.endswith(".sbp") and all(
        re.fullmatch(r"[a-zA-Z0-9_.-]+", part) and part not in (".", "..")
        for part in path.split("/")), "invalid package path")
    return f"https://raw.githubusercontent.com/{repo}/{commit}/{path}"


def download(repo, commit, path):
    endpoint = url(repo, commit, path)
    return subprocess.check_output([
        "curl", "-q", "-fsS", "--proto", "=https", "--max-time", "45",
        "--max-filesize", str(LIMIT), "--retry", "2", endpoint,
    ])


def inspect(data):
    require(0 < len(data) <= LIMIT, "invalid package size")
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        require(sum(f.file_size for f in package.infolist()) <= 128 * 1024 * 1024,
                "unpacked size too large")
        raw = package.read("plugin.json").decode("utf8")
        m = json.loads(raw)
        files = m.get("files", {})
        require(m["api"] == 1 and m["kind"] != "scripts", "unsupported API or plugin")
        require(sorted(package.namelist()) == sorted(["plugin.json", *files]), "unexpected files")
        for name, digest in files.items():
            require(hashlib.sha256(package.read(name)).hexdigest() == digest, name)
    return m, raw


def entry(repo, commit, path, data, items):
    url(repo, commit, path)
    m, raw = inspect(data)
    versions = [i for i in items if i["id"] == m["id"] and i["version"] == m["version"]]
    return dict(id=m["id"], repository=repo, version=m["version"], revision=len(versions)+1,
                commit=commit, path=path, sha256=hashlib.sha256(data).hexdigest(), manifest=raw)


def verify(i):
    data = download(i["repository"], i["commit"], i["path"])
    require(hashlib.sha256(data).hexdigest() == i["sha256"], i["path"])
    require(inspect(data)[1] == i["manifest"], "manifest bytes differ")


def check(items, previous=()):
    owners, pins, digests = {}, {}, set()
    for i in items:
        require(set(i) == set("id repository version revision commit path sha256 manifest".split()), "fields")
        key, repo = i["id"], i["repository"]
        require(re.fullmatch("[a-z][a-z0-9-]{0,63}", key), "plugin id")
        require(owners.setdefault(key, repo) == repo, "repository changed: " + key)
        url(repo, i["commit"], i["path"])
        require(re.fullmatch("[0-9a-f]{64}", i["sha256"]) and i["sha256"] not in digests, "digest")
        digests.add(i["sha256"])
        m = json.loads(i["manifest"])
        require((m["id"], m["version"]) == (key, i["version"]), "manifest mismatch")
        require(len(i["version"]) <= 32 and re.fullmatch(r"(0|[1-9][0-9]{0,18})(\.(0|[1-9][0-9]{0,18})){2}", i["version"]), "expected X.Y.Z")
        pin = key, i["version"], i["revision"]
        require(type(i["revision"]) is int and 0 < i["revision"] < 2**32 and pin not in pins, "revision")
        pins[pin] = i
    for old in previous:
        require(pins.get((old["id"], old["version"], old["revision"])) == old, "published pin changed")
    require(items and len(encode(items)) <= 2 * 1024 * 1024, "index size")


def encode(items):
    return (json.dumps(dict(schema=2, packages=items), ensure_ascii=False, indent=2) + "\n").encode()


def read(path):
    doc = json.loads(path.read_bytes())
    require(set(doc) == {"schema", "packages"} and doc["schema"] == 2, "schema")
    return doc["packages"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--add", nargs=3, metavar=("OWNER/REPO", "COMMIT", "PATH"))
    parser.add_argument("--base", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    items = read(INDEX)
    base = read(args.base) if args.base else []
    if args.add:
        items.append(entry(*args.add, download(*args.add), items))
    retired = read(ROOT / "retired.json")
    inactive = {i["id"] for i in retired}
    require(not any(i["id"] in inactive | {"qa-timed","domain-example"} for i in items),
            "test and retired packages cannot be listed")
    check(items + retired, base)
    if args.verify:
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(verify, [i for i in items if i not in base]))
    if args.add:
        INDEX.write_bytes(encode(items))
    print(len(items), "pinned builds,", len({i["id"] for i in items}), "plugins")


if __name__ == "__main__":
    main()
