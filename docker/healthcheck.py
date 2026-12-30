"""Health indicates process/HTTP activity, not RF reachability."""
import datetime as dt
import json
import sys
import urllib.request
from pathlib import Path

def monitor(data=Path("/app/datos"), now=None):
    try:
        value=json.loads((data/"estado_web.json").read_text(encoding="utf-8"))
        timestamp=dt.datetime.fromisoformat(value["updated_at"])
        age=((now or dt.datetime.now(dt.timezone.utc))-timestamp).total_seconds()
        return value["state"] in {"connecting","connected","retrying"} and -5<=age<=90
    except (ValueError,OSError,KeyError,TypeError):
        return False

def web():
    try:
        with urllib.request.urlopen("http://127.0.0.1:8765/api/overview",timeout=3) as response:
            return response.status==200 and isinstance(json.load(response).get("nodes"),list)
    except (OSError,ValueError,TypeError,AttributeError):
        return False

if __name__=="__main__":
    func={"monitor":monitor,"web":web}.get(sys.argv[1] if len(sys.argv)==2 else "")
    raise SystemExit(0 if func and func() else 1)
