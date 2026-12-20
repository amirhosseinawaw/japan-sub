#!/usr/bin/env python3
"""
Japan subscription builder.

Pipeline (runs on GitHub Actions every 30 minutes):
  1. Fetch public config lists published on GitHub (sources below).
  2. Extract proxy links with regex: vless / vmess / trojan / ss /
     hysteria2 / hy2 / tuic.
  3. Keep candidates whose remark says Japan (flag / JP / Japan /
     Tokyo / Osaka ...). Regex alone cannot tell where an IP lives,
     so the remark is only a first filter.
  4. Verify the real country of the server IP (resolving domains
     first) with ip-api.com batch lookup; keep only countryCode=JP.
  5. TCP-connect test host:port, keep reachable servers, sort by
     latency measured from the runner.
  6. Write sub.txt (base64 subscription for v2rayNG / Karing /
     sing-box clients), sub_plain.txt and stats.json.

Standard library only; no pip installs needed.
"""

import base64
import concurrent.futures
import json
import os
import re
import socket
import sys
import time
import urllib.parse
import urllib.request

# Public aggregator lists hosted on GitHub. Edit freely; a dead
# source is skipped, it never breaks the run.
SOURCES = [
    "https://raw.githubusercontent.com/barry-far/V2ray-Config/main/All_Configs_Sub.txt",
    "https://raw.githubusercontent.com/mahdibland/V2RayAggregator/master/sub/sub_merge.txt",
    "https://raw.githubusercontent.com/ermaozi/get_subscribe/main/subscribe/v2ray.txt",
    "https://raw.githubusercontent.com/peasoft/NoMoreWalls/master/list.txt",
    "https://raw.githubusercontent.com/AzadNetCH/Clash/main/AzadNet.txt",
    "https://raw.githubusercontent.com/ripaojiedian/freenode/main/sub",
]

LINK_RE = re.compile(
    r"(?:vless|vmess|trojan|ss|hysteria2|hy2|tuic)://[^\s'\"<>\]\)]+",
    re.IGNORECASE,
)
JAPAN_RE = re.compile(
    r"🇯🇵|japan|tokyo|osaka|nagoya|fukuoka|sapporo|yokohama|"
    r"(?<![a-z])jp(?![a-z])|日本|ژاپن",
    re.IGNORECASE,
)
MAX_SERVERS = int(os.environ.get("MAX_SERVERS", "100"))
TCP_TIMEOUT = 3.0


def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "japan-sub/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "ignore")


def maybe_b64_decode(text):
    """Subscription files are often one big base64 blob."""
    stripped = "".join(text.split())
    if "://" in text or len(stripped) < 100:
        return text
    try:
        dec = base64.b64decode(
            stripped + "=" * (-len(stripped) % 4), validate=False
        ).decode("utf-8", "ignore")
        return dec if "://" in dec else text
    except Exception:
        return text


def parse_link(link):
    """Return dict(protocol, host, port, remark, link) or None."""
    link = link.strip().rstrip(".,;")
    proto = link.split("://", 1)[0].lower()
    try:
        if proto == "vmess":
            body = link.split("://", 1)[1].split("#", 1)[0]
            body += "=" * (-len(body) % 4)
            cfg = json.loads(base64.b64decode(body).decode("utf-8", "ignore"))
            host, port = str(cfg.get("add", "")), int(cfg.get("port", 0))
            remark = str(cfg.get("ps", ""))
            if not host or not port:
                return None
            return {"protocol": proto, "host": host, "port": port,
                    "remark": remark, "link": link, "vmess_cfg": cfg}
        u = urllib.parse.urlsplit(link)
        host, port = u.hostname, u.port
        if not host or not port:
            return None
        return {"protocol": proto, "host": host, "port": port,
                "remark": urllib.parse.unquote(u.fragment or ""),
                "link": link}
    except Exception:
        return None


def dedupe_key(item):
    # Same server+credentials with a different remark is a duplicate.
    return item["link"].split("#", 1)[0] if item["protocol"] != "vmess" else (
        "vmess://" + str(item["vmess_cfg"].get("id", ""))
        + "@" + item["host"] + ":" + str(item["port"])
    )


def resolve(host):
    try:
        socket.inet_aton(host)
        return host  # already an IPv4 literal
    except OSError:
        pass
    if ":" in host:  # IPv6 literal
        return host
    try:
        return socket.gethostbyname(host)
    except OSError:
        return None


def geo_country(ips):
    """ip-api.com batch lookup -> {ip: countryCode}. Free tier:
    100 IPs/request, 45 requests/minute; we need only a few."""
    out = {}
    ips = sorted(set(ips))
    for i in range(0, len(ips), 100):
        chunk = ips[i:i + 100]
        body = json.dumps(
            [{"query": ip, "fields": "status,countryCode,query"} for ip in chunk]
        ).encode()
        req = urllib.request.Request(
            "http://ip-api.com/batch",
            data=body,
            headers={"Content-Type": "application/json",
                     "User-Agent": "japan-sub/1.0"},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                for row in json.loads(r.read().decode()):
                    if row.get("status") == "success":
                        out[row["query"]] = row.get("countryCode", "")
        except Exception as e:
            print(f"geo lookup failed for chunk {i}: {e}", file=sys.stderr)
        if i + 100 < len(ips):
            time.sleep(2)
    return out


def tcp_latency(host, port):
    start = time.monotonic()
    try:
        with socket.create_connection((host, port), timeout=TCP_TIMEOUT):
            return int((time.monotonic() - start) * 1000)
    except OSError:
        return None


def rename(item, index):
    name = f"🇯🇵 JP-{index:02d} | {item['protocol']} | {item['latency']}ms"
    if item["protocol"] == "vmess":
        cfg = dict(item["vmess_cfg"])
        cfg["ps"] = name
        body = base64.b64encode(
            json.dumps(cfg, ensure_ascii=False).encode()
        ).decode()
        return "vmess://" + body
    base = item["link"].split("#", 1)[0]
    return base + "#" + urllib.parse.quote(name)


def main():
    candidates, seen = [], set()
    total_links = 0
    for url in SOURCES:
        try:
            text = maybe_b64_decode(fetch(url))
        except Exception as e:
            print(f"skip source {url}: {e}", file=sys.stderr)
            continue
        links = LINK_RE.findall(text)
        total_links += len(links)
        print(f"{url.split('/')[3]}/{url.split('/')[4]}: {len(links)} links")
        for link in links:
            item = parse_link(link)
            if not item or not JAPAN_RE.search(item["remark"]):
                continue
            key = dedupe_key(item)
            if key in seen:
                continue
            seen.add(key)
            candidates.append(item)
    print(f"total links: {total_links}, Japan-labelled candidates: {len(candidates)}")

    # Resolve hosts, then verify the IP really is in Japan.
    with concurrent.futures.ThreadPoolExecutor(max_workers=50) as ex:
        ips = list(ex.map(lambda it: resolve(it["host"]), candidates))
    for item, ip in zip(candidates, ips):
        item["ip"] = ip
    candidates = [c for c in candidates if c["ip"]]
    countries = geo_country([c["ip"] for c in candidates])
    verified = [c for c in candidates if countries.get(c["ip"]) == "JP"]
    print(f"verified Japan IP: {len(verified)}")

    # Reachability test.
    with concurrent.futures.ThreadPoolExecutor(max_workers=50) as ex:
        lat = list(ex.map(lambda it: tcp_latency(it["ip"], it["port"]), verified))
    alive = []
    for item, ms in zip(verified, lat):
        if ms is not None:
            item["latency"] = ms
            alive.append(item)
    alive.sort(key=lambda it: it["latency"])
    alive = alive[:MAX_SERVERS]
    print(f"reachable: {len(alive)}")

    if not alive:
        # Never publish an empty subscription over a working one.
        print("no alive Japan servers; keeping previous sub.txt", file=sys.stderr)
        return 1

    lines = [rename(item, i + 1) for i, item in enumerate(alive)]
    plain = "\n".join(lines) + "\n"
    with open("sub_plain.txt", "w", encoding="utf-8") as f:
        f.write(plain)
    with open("sub.txt", "w", encoding="utf-8") as f:
        f.write(base64.b64encode(plain.encode()).decode() + "\n")
    stats = {
        "servers": len(lines),
        "protocols": {p: sum(1 for a in alive if a["protocol"] == p)
                      for p in sorted({a["protocol"] for a in alive})},
        "sources": len(SOURCES),
        "candidates_checked": len(candidates),
    }
    with open("stats.json", "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(json.dumps(stats, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
