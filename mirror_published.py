"""Copy already-published files exactly; no calls to trading or market APIs."""
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

MAX = 5 * 1024 * 1024
NAMES = ("market.json", "entry-performance.json", "scorecards.json", "recent.json")
SYMBOL = re.compile(r"[A-Z0-9.-]{1,15}\Z")
FUTURE_ROOTS = frozenset(("ES", "YM", "NQ"))

def read(path):
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= MAX:
        raise ValueError("Missing, unsafe, or oversized publication")
    blob = path.read_bytes()
    return blob, json.loads(blob)

def stamp(name, data):
    if name == "market.json":
        if not all(isinstance(data.get(k), dict) and data[k] for k in ("stocks", "funds")):
            raise ValueError("Empty market universe")
        if not isinstance(data.get("groups"), list) or len(data["groups"]) < 3:
            raise ValueError("Missing market groups")
        t = datetime.strptime(data["updated"].rsplit(" ", 1)[0], "%b %d, %Y %I:%M:%S %p")
        return t.replace(tzinfo=ZoneInfo("America/New_York")).timestamp()
    if name == "entry-performance.json":
        if not isinstance(data.get("rows"), list) or type(data.get("updatedAt")) not in (int, float):
            raise ValueError("Invalid performance publication")
        return data["updatedAt"]
    if name == "scorecards.json":
        if not data or not all(isinstance(v, dict) for v in data.values()):
            raise ValueError("Missing scorecards")
        rows = (r for frames in data.values() for r in frames.values())
    else:
        if not isinstance(data, list) or not data:
            raise ValueError("Missing recent publications")
        rows = iter(data)
    times = [r["time"] for r in rows if isinstance(r, dict) and type(r.get("time")) in (int, float) and r["time"] > 0]
    if not times:
        raise ValueError("Missing publication times")
    return max(times)

def mirror(market, signals, target):
    staged = {}
    def stage(rel, source):
        blob, data = read(source)
        dest = target / rel
        if dest.is_symlink() or dest.parent.is_symlink():
            raise ValueError("Unsafe destination")
        if rel in NAMES:
            now = stamp(rel, data)
            if dest.exists() and stamp(rel, read(dest)[1]) > now:
                raise ValueError("Out-of-order publication rejected")
        staged[rel] = blob
        return data

    universe = stage("market.json", market / "market.json")
    for name in NAMES[1:]:
        stage(name, signals / name)
    stocks, funds = set(universe["stocks"]), set(universe["funds"])
    if not all(SYMBOL.fullmatch(s) and s not in (".", "..") for s in stocks | funds):
        raise ValueError("Invalid symbol")
    # Futures are named ES=F/YM=F/NQ=F in the existing static release.
    # Never accept arbitrary "=" symbols or path components.
    futures = universe.get("futures", {})
    if not isinstance(futures, dict) or not set(futures).issubset(FUTURE_ROOTS):
        raise ValueError("Invalid or unsupported futures universe")
    futures_charts = {root + "=F" for root in futures}
    for folder, symbols, key in (("charts", stocks | funds | futures_charts, "series"), ("funds", funds, "holdings")):
        for symbol in sorted(symbols):
            rel = f"{folder}/{symbol}.json"
            data = stage(rel, market / rel)
            if not isinstance(data, dict) or key not in data or not isinstance(data[key], (list, dict)):
                raise ValueError("Invalid chart or holdings publication")
    # Validate complete input before writing anything; only one Git commit can publish it.
    changed = 0
    for rel, blob in staged.items():
        dest = target / rel
        if dest.exists() and dest.read_bytes() == blob:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(blob)
        changed += 1
    return {"stocks": len(stocks), "funds": len(funds), "files": len(staged), "changed": changed}

if __name__ == "__main__":
    try:
        print(json.dumps(mirror(*(Path(p) for p in sys.argv[1:]))))
    except (ValueError, OSError, TypeError, KeyError, AttributeError) as exc:
        # Do not emit private content or raw error details into public logs.
        raise SystemExit(f"Publication validation failed ({type(exc).__name__}); nothing pushed")
