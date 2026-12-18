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


ID = re.compile(r"[a-z][a-z0-9-]{0,47}")
HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")


def distinct(items, limit):
    require(isinstance(items, list) and 0 < len(items) <= limit
            and all(isinstance(x, str) for x in items) and len(set(items)) == len(items), "list")
    return set(items)


def label(text, size):
    require(isinstance(text, str) and 0 < len(text) <= size and text.strip()
            and all(ord(c) >= 32 and ord(c) != 127 for c in text), "text")


KINDS = {
    "decoder": {"extensions", "fallback", "probe_batch", "skip_with_marker"},
    "lyrics": {"suffixes"},
    "translation": {"suffixes"},
    "effects": set(),
    "javascript": set(),
    "sidecar": {"suffixes"},
    "js-command": {"domains"},
    "js-lyrics": {"suffixes"},
    "js-ui": {"placements", "hooks", "appearance"},
    "js-provider": {"domains", "sources"},
}
TARGETS = set("home sidebar track player settings selection album playlist cache".split())
EVENTS = set("app.ready library.changed track.changed playback.play playback.pause playback.seek queue.changed lyrics.loaded page.changed".split())


RELEASE = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}")


def release(text):
    return (isinstance(text, str) and len(text) <= 62 and RELEASE.fullmatch(text)
            and all(int(x) < 2**64 for x in text.split(".")))


def constraint(text):
    require(isinstance(text, str) and 1 <= len(text.split(",")) <= 8, "version range")
    for part in text.split(","):
        match = re.fullmatch(r"(?:>=|<=|[<>=~^])? *([0-9.]+)", part.strip(" "))
        require(match and release(match[1]), "version range")


def requirements(m):
    if "compatibility" in m:
        c = m["compatibility"]
        require(isinstance(c, dict) and set(c) == {"host"}, "compatibility")
        constraint(c["host"])
    if "requires" not in m:
        return set()
    items = m["requires"]
    require(isinstance(items, list) and 0 < len(items) <= len(KINDS), "dependencies")
    names = set()
    for item in items:
        if isinstance(item, dict):
            require(set(item) == {"capability", "version"}, "dependency fields")
            constraint(item["version"])
            item = item["capability"]
        require(isinstance(item, str) and item in KINDS and item not in names, "dependency")
        names.add(item)
    return names


def validate(m, packed=True):
    kind = m["kind"]
    require(m["api"] == 2 and kind in KINDS, "runtime")
    require(ID.fullmatch(m["id"]) and release(m["version"]) and len(m["version"]) <= 32, "id/version")
    label(m["name"], 128)
    label(m["description"], 768)
    dependencies = requirements(m)
    allowed = set("api id name kind version description requires compatibility".split()) | KINDS[kind]
    if packed:
        allowed.add("files")
    if kind.startswith("js-"):
        require(dependencies == {"javascript"}, "JavaScript engine")
        if packed:
            require(set(m["files"]) == {"main.js"} and re.fullmatch("[a-f0-9]{64}", m["files"]["main.js"]), "files")
    elif kind == "sidecar":
        require(not m.get("files"), "data-only association")
    else:
        allowed.update(("priority", "platforms", "source_commit", "signature"))
    require(m.keys() <= allowed, "fields for " + kind)
    if "domains" in m:
        hosts = distinct(m["domains"], 8)
        require(all(len(d) <= 253 and HOST.fullmatch(d) for d in hosts), "domain")
    if kind == "decoder" or "extensions" in m:
        distinct(m["extensions"], 96)
    if "suffixes" in m or kind in ("js-lyrics", "sidecar"):
        distinct(m["suffixes"], 32)
    for part in m.get("extensions", []) + m.get("suffixes", []):
        require(re.fullmatch(r"[a-zA-Z0-9_+-][a-zA-Z0-9._+-]{0,39}", part) and ".." not in part and not part.endswith("."), "file type")
        if kind == "js-lyrics":
            require(part.endswith((".lyrics.json", ".lyrics.txt")), "script suffix")
        if kind == "sidecar":
            require(part.rsplit(".", 1)[-1] in {"lrc", "ttml", "txt", "yrc"}, "text suffix")
    if kind == "js-ui":
        entries = m["placements"]
        require(isinstance(entries, list) and 1 <= len(entries) <= 8, "placements")
        distinct([p["id"] for p in entries], 8)
        for p in entries:
            require(set(p) == {"target", "id", "title"} and p["target"] in TARGETS and ID.fullmatch(p["id"]), "placement")
            label(p["title"], 32)
        if m.get("hooks"):
            require(distinct(m["hooks"], len(EVENTS)) <= EVENTS, "events")
    if kind != "js-provider":
        return
    require("domains" in m, "provider domains")
    ids, used = set(), set()
    require(isinstance(m["sources"], list) and 1 <= len(m["sources"]) <= 8, "sources")
    for s in m["sources"]:
        require(set(s) == {"id","name","domains","capabilities","outputs"}
                and ID.fullmatch(s["id"]) and s["id"] not in ids, "source")
        ids.add(s["id"])
        label(s["name"], 64)
        used.update(distinct(s["domains"], 8))
        caps = distinct(s["capabilities"], 2)
        outputs = distinct(s["outputs"], 3)
        require({"lyrics.fetch"} <= caps <= {"lyrics.fetch","lyrics.refresh"}, "capability")
        require(outputs <= {"word","line","translation"} and outputs & {"word","line"}, "outputs")
    require(used == hosts, "domain scope")


def inspect(data):
    require(0 < len(data) <= LIMIT, "invalid package size")
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        require(sum(f.file_size for f in package.infolist()) <= 128 * 1024 * 1024,
                "unpacked size too large")
        raw = package.read("plugin.json").decode("utf8")
        m = json.loads(raw)
        files = m.get("files", {})
        validate(m)
        if m["kind"].startswith("js-"):
            require(set(files) == {"main.js"} and len(package.read("main.js")) <= 131072, "script size")
            package.read("main.js").decode("utf8")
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
        require(release(i["version"]) and len(i["version"]) <= 32, "expected X.Y.Z")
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
    for item in items:
        validate(json.loads(item["manifest"]))
    check(items + retired, base)
    if args.verify:
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(verify, [i for i in items if i not in base]))
    if args.add:
        INDEX.write_bytes(encode(items))
    print(len(items), "pinned builds,", len({i["id"] for i in items}), "plugins")


if __name__ == "__main__":
    main()
