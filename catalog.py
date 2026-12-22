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


ID = re.compile(r"(?!(?:con|prn|aux|nul|com[0-9]|lpt[0-9])$)[a-z][a-z0-9-]{0,63}")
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
    "javascript": {"session_protocol"},
    "sidecar": {"suffixes"},
    "js-command": {"domains"},
    "js-lyrics": {"suffixes"},
    "js-ui": {"placements", "hooks", "appearance", "commands", "columns", "declarative"},
    "provider": {"domains", "provider", "placements", "declarative"},
    "js-provider": {"domains", "sources"},
}
PAGES = set("page-home page-library page-songs page-recent page-albums page-artists page-album page-source".split())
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


def package_edges(m):
    for field in ("depends", "conflicts"):
        links = m.get(field, {})
        require(isinstance(links, dict) and len(links) <= 16, field)
        for key, version in links.items():
            require(isinstance(key, str) and ID.fullmatch(key) and key != m["id"], field)
            constraint(version)
    require(not m.get("depends", {}).keys() & m.get("conflicts", {}).keys(), "contradictory edges")


def requirements(m):
    package_edges(m)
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


def page_layout(target, layout):
    require(isinstance(layout, dict) and "order" in layout and
            layout.keys() <= {"order","blocks","heading","append","before","after"}, "inline layout")
    home = target == "page-home"
    order = distinct(layout["order"], 3)
    require(order <= ({"featured","recent","custom"} if home else {"content","custom"}), "order")
    require(type(layout.get("append", False)) is bool, "append")
    if layout.get("append"):
        require(order == {"custom"} and "heading" not in layout, "append-only layout")
    anchors = layout.keys() & {"before", "after"}
    if anchors:
        require(len(anchors) == 1 and layout.get("append") and all(isinstance(layout[k], str)
                and ID.fullmatch(layout[k]) for k in anchors), "placement anchor")
    if "heading" in layout:
        label(layout["heading"],48)
    cells = layout.get("blocks", [])
    require(isinstance(cells,list) and len(cells)<=48 and bool(cells)==("custom" in order), "custom region")
    validate_cells(cells, 20 if home else 2)


def validate_cells(cells, rows, static=False):
    occupied=set()
    for b in cells:
        require(isinstance(b, dict) and {"col","row","span","kind"} <= b.keys()
                <= {"col","row","span","kind","label","value","bind","action","options"}, "block")
        x,y,w=b["col"],b["row"],b["span"]
        require(all(type(n) is int for n in (x,y,w)) and 0<=x<x+w<=12 and 0<=y<rows, "grid")
        used={(i,y) for i in range(x,x+w)}
        require(occupied.isdisjoint(used),"overlap")
        occupied.update(used)
        action=b.get("action","")
        require(isinstance(action,str),"action")
        callback = not static and action.startswith("event:") and ID.fullmatch(action[6:])
        if b["kind"]=="button":
            command = action.startswith("command:") and ID.fullmatch(action[8:])
            require(callback or command or action in (
                "toggle", "next", "previous", "like-now", "queue", "listen", "mute", "mode"
            ), "button")
        elif b["kind"] in ("menu","input","slider","switch"):
            require(callback,"event")
        else:
            require(not action and b["kind"] in ("text","metric","volume","progress","art"),"kind")
        if b["kind"]=="menu":
            options=b.get("options")
            require(isinstance(options,list) and 1<=len(options)<=12,"menu")
            for item in options:
                label(item,32)
        else:
            require(b.get("options",[])==[],"options")
        if b["kind"]=="slider":
            require(isinstance(b.get("value"),str) and re.fullmatch("[0-9]{1,3}",b["value"])
                    and int(b["value"])<=100,"slider")
        require(b.get("bind","") in ("","title","artist","album","elapsed","remaining","lyric","translation","playing","volume"),"binding")
        for field,length in (("label",48),("value",144)):
            if b.get(field,"")!="":
                label(b[field],length)


SECTIONS = {"online", "library", "folders", "lists", "extensions"}
ICONS = {"grid", "folder", "music", "album", "artist", "list", "heart", "star", "time", "lyrics", "plugin"}
ROUTES = {"home", "recent", "artists", "albums", "songs", "favorites", "history", "frequent", "cache"}


def links(items, maximum):
    require(isinstance(items, list) and len(items) <= maximum, "links")
    seen = set()
    for item in items:
        require(isinstance(item, dict) and item.keys() <= {"key", "title", "icon"}, "link")
        key = item.get("key")
        require(isinstance(key, str) and key not in seen, "link key")
        if key != "group":
            seen.add(key)
        if "title" in item:
            label(item["title"], 32)
        require(item.get("icon", "") in ICONS | {""}, "icon")
        yield key, item


def navigation(nav, placements):
    require(isinstance(nav, dict) and set(nav) == {"order", "items"}, "navigation")
    require(distinct(nav["order"], 5) <= SECTIONS, "section")
    widgets = {"widget:" + p["id"] for p in placements if p["target"] == "sidebar"}
    for key, item in links(nav["items"], 32):
        require(key in ROUTES | widgets or key == "group" and "title" in item, "route")


def validate_vfs(spec, m):
    vfs = spec.get("vfs")
    if "vfs" in spec:
        require(isinstance(vfs, dict) and set(vfs) == {"backend", "roots"}
                and vfs["backend"] in ("directory", "remote") and vfs["roots"], "vfs")
        for key, item in links(vfs["roots"], 16):
            require(re.fullmatch("[A-Za-z0-9_.-]{1,128}", key) and "title" in item, "mount")
        require(len({r["key"] for r in vfs["roots"]}) == len(vfs["roots"]), "root keys")
        if vfs["backend"] == "directory":
            require(len(vfs["roots"]) == 1 and key == "root" and spec["auth"] == "none"
                    and "domains" not in m and "network" not in spec and spec["actions"] == [], "local scope")
            return
    require("domains" in m, "remote domains")


def ui_style(appearance):
    require(isinstance(appearance, dict) and appearance.keys() <= {
        "accent", "sidebar", "canvas", "sidebar_width", "tile_width", "radius", "heading", "style", "navigation"
    }, "appearance")
    style = appearance.get("style", {})
    require(isinstance(style, dict) and style.keys() <= {
        "font", "gap", "shadow", "duration", "motion", "material", "slots"
    }, "style")
    if "font" in style:
        label(style["font"], 64)
    if "heading" in appearance:
        label(appearance["heading"], 24)
    for obj, limits in [(style, {"gap": (0, 24), "shadow": (0, 40), "duration": (0, 600)}),
                        (appearance, {"sidebar_width": (197, 260), "tile_width": (165, 285),
                                      "radius": (0, 36), "accent": (0, 0xffffff),
                                      "canvas": (0, 0xffffff), "sidebar": (0, 0xffffff)})]:
        for key, (lo, hi) in limits.items():
            if key in obj:
                require(type(obj[key]) is int and lo <= obj[key] <= hi, key)
    require(style.get("motion", "slide") in ("spring", "slide", "fade", "none"), "motion")
    require(style.get("material", "glass") in ("glass", "solid", "tint"), "material")
    slots = style.get("slots", {})
    require(isinstance(slots, dict) and slots.keys() <= {"dock", "lyrics", "cover"}, "slots")
    for name, blocks in slots.items():
        require(isinstance(blocks, list) and 1 <= len(blocks) <= 48, "slot blocks")
        validate_cells(blocks, 1 if name == "dock" else 6, static=True)
        if name == "dock":
            require(any(b.get("action") == "toggle" for b in blocks), "missing play control")


NATIVE = set(("toggle previous next volume-up volume-down mute mini like-now lyrics translation "
              "queue listen mode full stop home songs albums artists recent favorites settings plugins").split())
SURFACES = {"track", "library", "mini", "player", "sidebar", "queue", "lyrics", "double-click"}
COLUMN_FIELDS = {"format", "plays", "number", "lyrics", "favorite"}
HOTKEY = re.compile(r"(?:Ctrl\+(?:Alt\+)?|Alt\+)(?:Shift\+)?[A-Z0-9]")


def validate_commands(m):
    columns = m.get("columns", [])
    require(isinstance(columns, list) and len(columns) <= len(COLUMN_FIELDS), "columns")
    fields = set()
    for c in columns:
        require(isinstance(c, dict) and {"field", "title"} <= c.keys()
                <= {"field", "title", "before", "after", "badge"}, "column")
        key = c["field"]
        require(isinstance(key, str) and key in COLUMN_FIELDS and key not in fields, "column field")
        fields.add(key)
        label(c["title"], 10)
        require(type(c.get("badge", False)) is bool, "column badge")
        require(not ("before" in c and "after" in c), "column order")
        for name in ("before", "after"):
            if name in c:
                require(isinstance(c[name], str) and c[name] in COLUMN_FIELDS and c[name] != key, "column anchor")
    placements = m.get("placements", [])
    widgets = {"widget:" + p["id"] for p in placements if "layout" not in p}
    commands = m.get("commands", [])
    require(isinstance(commands, list) and len(commands) <= 16, "commands")
    ids = set()
    for c in commands:
        require(isinstance(c, dict) and {"id", "title", "action"} <= c.keys()
                <= {"id", "title", "action", "surfaces", "when", "shortcut"}, "command fields")
        require(isinstance(c["id"], str) and ID.fullmatch(c["id"]) and c["id"] not in ids, "command id")
        ids.add(c["id"])
        label(c["title"], 32)
        require(isinstance(c["action"], str) and c["action"] in NATIVE | widgets, "command action")
        if c.get("surfaces", []) != []:
            require(distinct(c["surfaces"], len(SURFACES)) <= SURFACES, "command surfaces")
        require(c.get("when", "") in ("", "track", "playing", "paused", "selection"), "command condition")
        key = c.get("shortcut", "")
        require(isinstance(key, str) and (not key or HOTKEY.fullmatch(key)), "command shortcut")
    blocks = [p.get("layout", {}).get("blocks", []) for p in placements]
    blocks.extend(m.get("appearance", {}).get("style", {}).get("slots", {}).values())
    for cells in blocks:
        for b in cells:
            action = b.get("action", "")
            if action.startswith("command:"):
                require(action[8:] in ids, "unknown command")
            if m.get("declarative"):
                require(not action.startswith("event:"), "script callback")


def validate(m, packed=True):
    kind = m["kind"]
    require(m["api"] == 2 and kind in KINDS, "runtime")
    require(ID.fullmatch(m["id"]) and release(m["version"]) and len(m["version"]) <= 32, "id/version")
    label(m["name"], 128)
    label(m["description"], 768)
    dependencies = requirements(m)
    allowed = set("api id name kind version description requires compatibility depends conflicts".split()) | KINDS[kind]
    if packed:
        allowed.add("files")
    require(type(m.get("declarative", False)) is bool, "declarative")
    if "session_protocol" in m:
        require(type(m["session_protocol"]) is int and m["session_protocol"] == 1, "session protocol")
    if m.get("declarative"):
        require(kind in ("js-ui", "provider") and "javascript" not in dependencies and not m.get("hooks")
                and not m.get("domains") and (not packed or m.get("files") == {}), "declarative package")
    elif kind.startswith("js-") or kind == "provider":
        require("javascript" in dependencies, "JavaScript engine")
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
    if "appearance" in m:
        ui_style(m["appearance"])
    if kind == "js-ui" or kind == "provider" and "placements" in m:
        entries = m.get("placements", [])
        if "navigation" in m.get("appearance", {}):
            navigation(m["appearance"]["navigation"], entries)
        else:
            require(entries or "appearance" in m or m.get("commands") or m.get("columns"), "placements")
        require(isinstance(entries, list) and len(entries) <= 8, "placements")
        if entries:
            distinct([p["id"] for p in entries], 8)
        pages = set()
        for p in entries:
            target = p.get("target")
            if target in PAGES:
                require(set(p)=={"target","id","title","layout"} and target not in pages,"page")
                pages.add(target)
                page_layout(target,p["layout"])
                require(all(p["layout"].get(k) != m["id"] for k in ("before", "after")), "self anchor")
            else:
                require(not m.get("declarative") and set(p)=={"target","id","title"} and target in TARGETS,"placement")
            require(ID.fullmatch(p["id"]),"placement id")
            label(p["title"], 32)
            if kind == "provider":
                require(p["target"] in ("home", "sidebar", "page-source"), "provider placement")
        if m.get("hooks"):
            require(distinct(m["hooks"], len(EVENTS)) <= EVENTS, "events")
    validate_commands(m)
    if kind == "provider":
        spec = m.get("provider")
        require(isinstance(spec, dict)
                and set(spec) - {"network", "vfs"} == {"protocol", "auth", "actions"}
                and type(spec["protocol"]) is int and spec["protocol"] == 1
                and spec["auth"] in ("qr", "none"), "music provider")
        validate_vfs(spec, m)
        if m.get("declarative"):
            require(spec.get("vfs", {}).get("backend") == "directory", "declarative mount")
        if "network" in spec:
            roles = spec["network"]
            require(isinstance(roles, dict) and set(roles) == {"auth", "catalog", "write", "media"}
                    and roles["auth"], "provider network groups")
            used = set()
            for group in roles.values():
                if group != []:
                    used.update(distinct(group, 8))
            require(used == set(m["domains"]), "provider network domains")
        actions = spec["actions"]
        require(actions == [] or all(ID.fullmatch(a) for a in distinct(actions, 16)), "music actions")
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
        caps = distinct(s["capabilities"], 3)
        outputs = distinct(s["outputs"], 3)
        require({"lyrics.fetch"} <= caps <= {"lyrics.fetch", "lyrics.refresh", "lyrics.supplement"}, "capability")
        require("lyrics.supplement" not in caps or "translation" in outputs, "translation output required")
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
        if not m.get("declarative") and (m["kind"].startswith("js-") or m["kind"] == "provider"):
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


def interval(text):
    """Convert the API's stable X.Y.Z semver subset to a half-open interval."""
    lower, upper = (0, 0, 0), (2**64, 0, 0)
    for comp in text.split(","):
        op, digits = re.fullmatch(r"(>=|<=|[<>=~^])? *([0-9.]+)", comp.strip()).groups()
        v = a, b, c = tuple(map(int, digits.split(".")))
        after = (a, b, c + 1)
        if op not in ("<", "<="):
            lower = max(lower, after if op == ">" else v)
        if op not in (">", ">="):
            if op == "<":
                limit = v
            elif op in ("=", "<="):
                limit = after
            elif op == "~":
                limit = (a, b + 1, 0)
            else:  # bare versions, like ^, follow the first non-zero component
                limit = (a + 1, 0, 0) if a else (0, b + 1, 0) if b else after
            upper = min(upper, limit)
    return lower, upper


def accepts(spec, version):
    lo, hi = interval(spec)
    return lo <= tuple(map(int, version.split("."))) < hi


def check_dependencies(packages):
    """Every active pin needs at least one co-installable dependency tree.
    Old and new versions may coexist in the index, never in a single profile.
    """
    by_id, by_kind = {}, {}
    for m in packages:
        by_id.setdefault(m["id"], []).append(m)
        by_kind.setdefault(m["kind"], []).append(m)
        if m["kind"] in ("js-lyrics", "js-provider"):
            by_kind.setdefault("lyrics", []).append(m)

    def needs(m):
        for key, spec in m.get("depends", {}).items():
            yield by_id.get(key, []), spec
        for req in m.get("requires", []):
            if isinstance(req, str):
                yield by_kind.get(req, []), None
            else:
                yield by_kind.get(req["capability"], []), req["version"]

    def excludes(a, b):
        rule = a.get("conflicts", {}).get(b["id"])
        return rule is not None and accepts(rule, b["version"])

    def possible(root):
        # Explicit stack and a search budget keep malformed PRs bounded.
        stack = [([([root], None, ())], {}, (0, 0, 0), (2**64, 0, 0))]
        work = 0
        while stack:
            pending, chosen, lo, hi = stack.pop()
            if not pending:
                return True
            options, rule, ancestors = pending.pop()
            for m in options:
                work += 1
                require(work <= 20000, "dependency search limit " + root["id"])
                key = m["id"]
                if key in ancestors or rule and not accepts(rule, m["version"]):
                    continue
                if key in chosen:
                    if chosen[key] is m:
                        stack.append((pending, chosen, lo, hi))
                    continue
                if any(excludes(p, m) or excludes(m, p) for p in chosen.values()):
                    continue
                bounds = interval(m.get("compatibility", {}).get("host", ">=0.0.0"))
                begin, end = max(bounds[0], lo), min(bounds[1], hi)
                if begin < end:
                    more = [(opts, spec, (*ancestors, key)) for opts, spec in needs(m)]
                    stack.append((pending + more, {**chosen, key: m}, begin, end))
        return False

    for m in packages:
        require(possible(m), f"dependency cycle, conflict or missing version for {m['id']}@{m['version']}")


def current_revisions(items):
    """A later revision supersedes earlier pins of the exact same release."""
    latest = {}
    for item in items:
        key = item["id"], item["version"]
        if key not in latest or latest[key]["revision"] < item["revision"]:
            latest[key] = item
    return [json.loads(pin["manifest"]) for pin in latest.values()]


def check(items, previous=()):
    owners, pins, digests = {}, {}, set()
    for i in items:
        require(set(i) == set("id repository version revision commit path sha256 manifest".split()), "fields")
        key, repo = i["id"], i["repository"]
        require(isinstance(key, str) and ID.fullmatch(key), "plugin id")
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


def check_active(items, retired):
    blocked = {i["id"] for i in retired} | {"qa-timed", "domain-example", "mock-music", "netease-music"}
    require(not any(i["id"] in blocked for i in items), "test, withdrawn and retired packages cannot be listed")
    for item in items:
        validate(json.loads(item["manifest"]))
    check_dependencies(current_revisions(items))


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
    check_active(items, retired)
    check(items + retired, base)
    if args.verify:
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(verify, [i for i in items if i not in base]))
    if args.add:
        INDEX.write_bytes(encode(items))
    print(len(items), "pinned builds,", len({i["id"] for i in items}), "plugins")


if __name__ == "__main__":
    main()
