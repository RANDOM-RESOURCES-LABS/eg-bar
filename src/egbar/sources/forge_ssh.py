"""EG-FORGE health: the old EG Bar's read-only ssh probe (standing approval D9). One round trip reads the proxy
container, EG CTRL, backups, disk, RAM, containers, the Cohere month count and the proxy's recent usage log.

Nothing here changes anything on the server: every command in PROBE only reads."""

from __future__ import annotations

import json
import os
from typing import Any

from egbar import procs
from egbar.config import app_dir
from egbar.model import SourceResult
from egbar.sources import Context
from egbar.sources.usage_log import parse_rows

TIMEOUT = 20.0
PROBE = r"""
h=$(docker inspect -f '{{if eq .State.Status "running"}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}} {{.RestartCount}}' ai-proxy-litellm 2>/dev/null || echo missing 0)
c=$(systemctl is-active eg-ctrl 2>/dev/null); [ "$c" = active ] && ! curl -s -m 3 -o /dev/null http://127.0.0.1:8765/healthz && c="not answering"
b=$(systemctl show chronos-backup.service -p Result --value 2>/dev/null)
bt=$(journalctl -u chronos-backup --no-pager -o short-iso -g "backup ok" -n 1 2>/dev/null | awk 'NR==1{print substr($1,1,16)}')
m=$(systemctl show eg-forge-mirror.service -p Result --value 2>/dev/null)
d=$(df --output=pcent / | tail -1 | tr -dc 0-9)
r=$(awk '/MemAvailable/{printf "%.1f", $2/1048576}' /proc/meminfo)
n=$(docker ps -q | wc -l)
co=$(docker exec ai-proxy-litellm python3 -c 'import json,time
t=time.localtime(); ms=time.mktime((t.tm_year,t.tm_mon,1,0,0,0,0,0,-1)); n=0
for l in open("/data/usage.jsonl"):
    if "cohere" in l:
        try: r=json.loads(l)
        except ValueError: continue
        n+=r.get("provider")=="cohere" and r.get("ts",0)>=ms and not r.get("cache")
print(n)' 2>/dev/null)
echo "{\"proxy\":\"${h% *}\",\"restarts\":${h#* },\"ctrl\":\"$c\",\"backup\":\"$b\",\"backup_at\":\"$bt\",\"mirror\":\"$m\",\"disk\":${d:-0},\"ram_gb\":${r:-0},\"running\":$n,\"cohere_month\":${co:-null}}"
echo ---
docker exec ai-proxy-litellm tail -n 3000 /data/usage.jsonl 2>/dev/null
"""  # noqa: E501 (shell kept as in the old EG Bar)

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
    if not isinstance(info.get("cohere_month"), int) or isinstance(info.get("cohere_month"), bool):
        info["cohere_month"] = None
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
    if not host:  # not set up in Settings: nothing to check, and nothing wrong
        return SourceResult("forge", True, {"set_up": False, "info": None, "rows": []})
    argv = ["ssh", "-o", "ConnectTimeout=10", "-o", "BatchMode=yes", host, PROBE]
    try:
        r = procs.run(argv, timeout=TIMEOUT)
    except procs.ToolMissing:
        rows, at = _cached_rows()
        return SourceResult.fail("forge", "ssh is not installed on this computer", rows=rows, rows_at=at)
    except procs.ToolTimeout:
        rows, at = _cached_rows()
        return SourceResult.fail(
            "forge", f"EG-FORGE did not answer its health check in {TIMEOUT:g} s", rows=rows, rows_at=at
        )
    if r.code != 0:
        rows, at = _cached_rows()
        err = r.err.lower()
        if "could not resolve hostname" in err and host in err:
            reason = f"ssh to {host} is not set up on this computer"
        elif "permission denied" in err:
            reason = f"ssh key for {host} was refused"
        elif "timed out" in err:
            reason = "EG-FORGE did not answer ssh in time (busy or off)"
        else:
            reason = "EG-FORGE is off or unreachable"
        return SourceResult.fail("forge", reason, rows=rows, rows_at=at)
    info, log = parse(r.out)
    if info is None:
        rows, at = _cached_rows()
        return SourceResult.fail("forge", "EG-FORGE answered with something unexpected", rows=rows, rows_at=at)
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
