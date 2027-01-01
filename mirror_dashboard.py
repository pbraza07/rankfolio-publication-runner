"""Mirror exact already-published legacy dashboard assets into a private staging directory.

This is not a trading, order, broker, or notification integration. It is a
separate publication step after the existing core member mirror has succeeded.
"""
import hashlib
import json
import sys
from pathlib import Path

MAX = 5 * 1024 * 1024
STATIC_JSON = {
    "data-updates.json": ("snapshot", "rankings"),
    "etf-catalog.json": ("fields", "rows"),
    "sector-performance.json": ("sectors", "prices"),
    "market-sessions.json": ("equities", "futures"),
    "history-refresh.json": ("requestId", "state"),
    "v4.json": ("version", "results"),
    "v4-forward.json": ("asOf", "results"),
    **{f"changes-{i}.json": ("first", "last", "events") for i in range(3)},
}
STATIC_ASSETS = (
    "index.html", "app.js", "style.css", "market_tools.js", "i18n.js", "v4.html",
    "manifest.webmanifest", "signal-sw.js", "api/schwab/callback.html",
    "rankfolio-192.png", "rankfolio-512.png", "rankfolio-touch.png",
)
OTHER = {
    "status.json": ("scanSlot", "complete"),
    "adaptive.json": ("asOf", "results"),
    "trend.json": ("asOf", "results"),
    "independent.json": ("asOf", "candidates"),
}

def read(root, name, keys=None):
    path = root / name
    if any(p.is_symlink() for p in (path, *path.parents)) or not path.is_file():
        raise ValueError("Missing or unsafe dashboard asset")
    if not 0 < path.stat().st_size <= MAX:
        raise ValueError("Dashboard asset size rejected")
    data = path.read_bytes()
    if keys is not None:
        value = json.loads(data)
        if not isinstance(value, dict) or not all(k in value for k in keys):
            raise ValueError("Unexpected dashboard JSON shape")
    if path.suffix == ".png" and not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Invalid image")
    return data

def mirror(static, signals, adaptive, trend, independent, target):
    # Build and validate the full inventory before touching the target.
    result = {}
    for name, keys in STATIC_JSON.items():
        result["static/" + name] = read(static, name, keys)
    for name in STATIC_ASSETS:
        result["static/" + name] = read(static, name, () if name.endswith(".webmanifest") else None)
    for source, name in ((signals, "status.json"), (adaptive, "adaptive.json"),
                         (trend, "trend.json"), (independent, "independent.json")):
        result["signals/" + name] = read(source, name, OTHER[name])
    manifest = {name: {"bytes":len(blob), "sha256":hashlib.sha256(blob).hexdigest()}
                for name, blob in sorted(result.items())}
    result["manifest.json"] = (json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n").encode()
    out = target / "dashboard"
    for name in result:
        dst = out / name
        if any(p.is_symlink() for p in (dst, *dst.parents)):
            raise ValueError("Unsafe dashboard destination")
    count = 0
    for name, blob in result.items():
        dst = out / name
        if dst.exists() and dst.read_bytes() == blob:
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(blob)
        count += 1
    return {"assets": len(manifest), "changed":count}

if __name__ == "__main__":
    try:
        if len(sys.argv) != 7:
            raise ValueError("Invalid arguments")
        print(json.dumps(mirror(*(Path(p) for p in sys.argv[1:]))))
    except (ValueError, OSError, TypeError, KeyError, AttributeError) as exc:
        raise SystemExit(f"Dashboard publication rejected ({type(exc).__name__}); no commit made")
