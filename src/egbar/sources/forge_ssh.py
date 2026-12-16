"""Home server health: a read-only ssh probe. One round trip reads disk, free memory and running containers, and
whatever the owner named in Settings: the AI proxy container (health, restarts, its usage log and its calls this
month per provider and model), a control panel service, a backup service and a backup copy service. Nothing
about any server is built in.

Nothing here changes anything on the server: every command in PROBE only reads."""

from __future__ import annotations

import json
import os
import shlex
from typing import Any

from egbar import procs
from egbar.config import Forge, app_dir, check_value, server_name
from egbar.model import SourceResult
from egbar.sources import Context
from egbar.sources.usage_log import parse_rows

TIMEOUT = 20.0
PROBE = r"""
h="none 0"; [ -n "$PC" ] && h=$(docker inspect -f '{{if eq .State.Status "running"}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}} {{.RestartCount}}' "$PC" 2>/dev/null || echo missing 0)
c=""; if [ -n "$CS" ]; then c=$(systemctl is-active "$CS" 2>/dev/null); [ "$c" = active ] && [ -n "$CH" ] && ! curl -s -m 3 -o /dev/null "$CH" && c="not answering"; fi
b=""; bt=""; if [ -n "$BS" ]; then b=$(systemctl show "$BS" -p Result --value 2>/dev/null); bt=$(date -d "$(systemctl show "$BS" -p ExecMainExitTimestamp --value 2>/dev/null)" +%Y-%m-%dT%H:%M 2>/dev/null); fi
m=""; [ -n "$MS" ] && m=$(systemctl show "$MS" -p Result --value 2>/dev/null)
d=$(df --output=pcent / | tail -1 | tr -dc 0-9)
r=$(awk '/MemAvailable/{printf "%.1f", $2/1048576}' /proc/meminfo)
n=$(docker ps -q 2>/dev/null | wc -l)
mo=""; [ -n "$PC" ] && [ -n "$PL" ] && mo=$(docker exec "$PC" python3 -c 'import json,sys,time
t=time.localtime(); ms=time.mktime((t.tm_year,t.tm_mon,1,0,0,0,0,0,-1)); n={}
for l in open(sys.argv[1]):
    if l.startswith("{\"ts\": "):
        try:
            if float(l[7:l.index(",")])<ms: continue
        except ValueError: pass
    try: r=json.loads(l)
    except ValueError: continue
    if not isinstance(r,dict) or not r.get("model") or r.get("cache") or not isinstance(r.get("ts"),(int,float)) or r["ts"]<ms: continue
    k="\t".join(str(r.get(x) or "") for x in ("provider","model","alias")); n[k]=n.get(k,0)+1
print(json.dumps(n,separators=(",",":")))' "$PL" 2>/dev/null)
echo "{\"proxy\":\"${h% *}\",\"restarts\":${h#* },\"ctrl\":\"$c\",\"backup\":\"$b\",\"backup_at\":\"$bt\",\"mirror\":\"$m\",\"disk\":${d:-0},\"ram_gb\":${r:-0},\"running\":$n,\"month\":${mo:-null}}"
echo ---
[ -n "$PC" ] && [ -n "$PL" ] && docker exec "$PC" tail -n 3000 "$PL" 2>/dev/null
"""  # noqa: E501
PROBE_VARS = (  # shell variable -> Forge field; values are checked (config.CHECK_FIELDS) and quoted before use
    ("PC", "proxy_container"),
    ("PL", "proxy_log"),
    ("CS", "panel_service"),
    ("CH", "panel_health"),
    ("BS", "backup_service"),
    ("MS", "copy_service"),
)


def probe_script(forge: Forge) -> str:
    """The read-only probe with the owner's own names set at the top. A value that is not a plain name, path or
    address never reaches the server (it counts as not set)."""
    head = " ".join(f"{var}={shlex.quote(check_value(field, getattr(forge, field)))};" for var, field in PROBE_VARS)
    return head + "\n" + PROBE.lstrip("\n")


FIELDS: dict[str, type | tuple[type, ...]] = {
    "proxy": str,
    "restarts": int,
    "ctrl": str,
    "backup": str,
    "backup_at": str,
    "mirror": str,
    "disk": int,
    "ram_gb": (int, str),
    "running": int,
}


def cache_path() -> os.PathLike[str]:
    return app_dir() / "usage-forge.jsonl"


def parse(stdout: str) -> tuple[dict[str, Any] | None, str]:
    """Split the probe's answer into (health, usage log text). health None = unexpected answer."""
    if "---" not in stdout:
        return None, ""
    head, _, log = stdout.partition("---\n")
    try:
        info = json.loads(head.strip().splitlines()[-1], parse_float=str)
    except (ValueError, IndexError):
        return None, ""
    if not isinstance(info, dict):
        return None, ""
    for key, kind in FIELDS.items():
        if not isinstance(info.get(key), kind) or isinstance(info.get(key), bool):
            return None, ""
    info["ram_gb"] = str(info["ram_gb"])
    if not isinstance(info.get("month"), dict):
        info["month"] = None  # calls this month per provider/model/alias (usage.server_month reads it)
    return info, log


def _cached_rows() -> tuple[list[dict[str, Any]], float | None]:
    p = cache_path()
    try:
        text = open(p, encoding="utf-8").read()  # noqa: SIM115
        return parse_rows(text), os.path.getmtime(p)
    except OSError:
        return [], None


def check(ctx: Context) -> SourceResult:
    host = ctx.config.forge.ssh_host
    name = server_name(ctx.config)
    if not host:  # not set up in Settings: nothing to check, and nothing wrong
        return SourceResult("forge", True, {"set_up": False, "info": None, "rows": []})
    argv = ["ssh", "-o", "ConnectTimeout=10", "-o", "BatchMode=yes", host, probe_script(ctx.config.forge)]
    try:
        r = procs.run(argv, timeout=TIMEOUT)
    except procs.ToolMissing:
        rows, at = _cached_rows()
        return SourceResult.fail("forge", "ssh is not installed on this computer", rows=rows, rows_at=at)
    except procs.ToolTimeout:
        rows, at = _cached_rows()
        return SourceResult.fail(
            "forge", f"{name} did not answer its health check in {TIMEOUT:g} s", rows=rows, rows_at=at
        )
    if r.code != 0:
        rows, at = _cached_rows()
        err = r.err.lower()
        if "could not resolve hostname" in err and host in err:
            reason = f"ssh to {host} is not set up on this computer"
        elif "permission denied" in err:
            reason = f"ssh key for {host} was refused"
        elif "timed out" in err:
            reason = f"{name} did not answer ssh in time (busy or off)"
        else:
            reason = f"{name} is off or unreachable"
        return SourceResult.fail("forge", reason, rows=rows, rows_at=at)
    info, log = parse(r.out)
    if info is None:
        rows, at = _cached_rows()
        return SourceResult.fail("forge", f"{name} answered with something unexpected", rows=rows, rows_at=at)
    rows = parse_rows(log)
    if log.strip():
        try:
            p = cache_path()
            os.makedirs(os.path.dirname(p), exist_ok=True)
            tmp = f"{os.fspath(p)}.tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(log)
            os.replace(tmp, p)
        except OSError:
            pass
    return SourceResult("forge", ok=True, data={"info": info, "rows": rows, "rows_at": None})
