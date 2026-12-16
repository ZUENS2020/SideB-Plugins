"""Import trusted Side B release archives into an append-only, content-addressed catalog."""

import hashlib, io, json, sys, zipfile
from pathlib import Path

root = Path(__file__).resolve().parent
index = root / "index.json"
entries = json.loads(index.read_text("utf8")) if index.exists() else []
objects = root / "packages"
objects.mkdir(exist_ok=True)


def add(data):
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        raw = package.read("plugin.json").decode()
        m = json.loads(raw)
        if m["kind"] == "scripts":
            return
        assert m["api"] == 1 and set(package.namelist()) == {
            "plugin.json",
            *m.get("files", {}),
        }
        for name, expected in m.get("files", {}).items():
            assert hashlib.sha256(package.read(name)).hexdigest() == expected
    if any(e["manifest"] == raw for e in entries):
        return
    digest = hashlib.sha256(data).hexdigest()
    (objects / (digest + ".sbp")).write_bytes(data)
    entries.append({"sha256": digest, "manifest": raw})


for arg in sys.argv[1:]:
    path = Path(arg)
    if path.suffix == ".sbp":
        add(path.read_bytes())
    else:
        with zipfile.ZipFile(path) as z:
            for name in sorted(z.namelist()):
                if name.startswith("Plugins/") and name.endswith(".sbp"):
                    add(z.read(name))
assert entries
index.write_text(
    json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
)
print(len(entries), "packages")
