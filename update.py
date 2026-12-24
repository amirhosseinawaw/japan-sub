#!/usr/bin/env python3
"""
Smart subscription builder v2 (Japan-first, multi-country).

Pipeline (runs on GitHub Actions every 30 minutes):
  1. Fetch public config lists published on GitHub (SOURCES below)
     and recent posts from public Telegram channels
     (TELEGRAM_CHANNELS below, via the t.me/s/ web preview).
  2. Extract proxy links with regex: vless / vmess / trojan / ss /
     hysteria2 / hy2 / tuic. Parse every link (host, port, params).
  3. Resolve every host and look the IP up in an offline GeoIP
     country database (Country.mmdb, downloaded by the workflow).
     This finds servers in the target countries even when their
     remark says nothing about location. Falls back to ip-api.com
     batch lookup for remark-labelled candidates if the mmdb is
     missing.
  4. TCP-connect test, then a REAL test: sing-box is started with
     one local SOCKS inbound per candidate and curl fetches a
     generate_204 URL through each proxy, so dead-but-listening
     servers are dropped. The best candidates also get a real
     download-speed test.
  5. Stability memory: history.json remembers how often each
     server passed in past runs; proven servers rank higher.
  6. Outputs (all sorted best-first, names carry flag / latency /
     speed / stability stars):
       sub.txt        Japan, base64 (v2rayNG / Karing)  [main link]
       sub_plain.txt  Japan, plain links
       sub_all.txt    all countries, base64
       sub_kr/de/nl/sg/fi.txt   per-country base64
       clash.yaml     Mihomo/Clash full config
       singbox.json   sing-box config (selector + urltest)
       stats.json     run statistics
       history.json   stability memory

Needs: maxminddb + pyyaml (pip), sing-box binary + curl for the
real test. Every optional piece degrades gracefully: without
sing-box the list is TCP-ranked like v1, without the mmdb it is
remark-filtered like v1.
"""

import base64
import concurrent.futures
import hashlib
import html
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

SOURCES = [
    "https://raw.githubusercontent.com/barry-far/V2ray-Config/main/All_Configs_Sub.txt",
    "https://raw.githubusercontent.com/SoliSpirit/v2ray-configs/main/all_configs.txt",
    "https://raw.githubusercontent.com/mahdibland/V2RayAggregator/master/sub/sub_merge.txt",
    "https://raw.githubusercontent.com/AzadNetCH/Clash/main/AzadNet.txt",
    "https://raw.githubusercontent.com/peasoft/NoMoreWalls/master/list.txt",
    "https://raw.githubusercontent.com/ermaozi/get_subscribe/main/subscribe/v2ray.txt",
    "https://raw.githubusercontent.com/ts-sf/fly/main/v2",
    "https://raw.githubusercontent.com/ndsphonemy/proxy-sub/main/speed.txt",
    "https://raw.githubusercontent.com/ripaojiedian/freenode/main/sub",
    "https://raw.githubusercontent.com/vorz1k/v2box/main/supreme_vpns_1.txt",
    "https://raw.githubusercontent.com/vorz1k/v2box/main/supreme_vpns_2.txt",
    "https://raw.githubusercontent.com/vorz1k/v2box/main/supreme_vpns_3.txt",
    "https://raw.githubusercontent.com/freeVpnMan/abc-configs-free-vpn-proxy/main/README.md",
    "https://raw.githubusercontent.com/Alirewa/V2ray-Configs/main/config.txt",
    "https://raw.githubusercontent.com/Alirewa/V2ray-Configs/main/sub1.txt",
    "https://raw.githubusercontent.com/SoliSpirit/SolVPN/main/all_configs.txt",
    "https://raw.githubusercontent.com/mheidari98/.proxy/main/all",
    "https://raw.githubusercontent.com/ALIILAPRO/v2rayNG-Config/main/server.txt",
    "https://raw.githubusercontent.com/MatinGhanbari/v2ray-configs/main/subscriptions/v2ray/all_sub.txt",
]

# Public Telegram channels whose recent posts are scanned through
# the t.me/s/<channel> web preview (no account or token needed).
# Only channels verified to post raw config links are listed.
TELEGRAM_CHANNELS = [
    "abc_vpn_configs",
    "PrivateVPNs",
    "VlessConfig",
    "FreakConfig",
    "EliV2ray",
    "V2rayNG3",
    "Easy_Free_VPN",
    "v2ray_for_free",
    "FreeV2rays",
    "CAA_V2ray",
    "supreme_vpns",
    "proxystore11",
    "DirectVPN",
    "VmessProtocol",
    "yaney_01",
    "v2ray_outlineir",
    "Outline_Vpn",
    "v2rayan",
    "free4allVPN",
    "vpn_ocean",
    "configV2rayForFree",
    "iranvpnet",
    "Daily_Configs",
    "v2ray_config",
    "vless_vmess",
    "DailyV2ray",
    "v2rayfree",
    "FreeV2rayConfig",
    "v2rayngvpn",
    "v2box",
    "SolVPN",
]
TELEGRAM_PAGES = 3  # preview pages per channel (newest first)

# country -> (flag, final cap, real-test candidates)
COUNTRIES = {
    "JP": ("🇯🇵", 100, 200),
    "KR": ("🇰🇷", 100, 200),
    "DE": ("🇩🇪", 80, 90),
    "NL": ("🇳🇱", 80, 90),
    "US": ("🇺🇸", 80, 90),
    "FI": ("🇫🇮", 80, 90),
}
# Quality gates: a shorter fast list beats a long slow one.
MAX_TCP_MS = 100000  # no scanning cut: sing-box AUTO tests on Amir connection    # drop candidates whose bare TCP connect is slower
MAX_REAL_MS = 450   # proven servers slower than this stay out ...
RELAXED_REAL_MS = 650  # ... unless a country would end up nearly empty
LABEL_RE = {
    "JP": re.compile(r"🇯🇵|japan|tokyo|osaka|nagoya|fukuoka|sapporo|yokohama|(?<![a-z])jp(?![a-z])|日本|ژاپن", re.I),
    "KR": re.compile(r"🇰🇷|south korea|korea|seoul|busan|incheon|(?<![a-z])kr(?![a-z])|대한민국|한국|کره جنوبی|سئول", re.I),
    "DE": re.compile(r"🇩🇪|germany|frankfurt|berlin|munich|(?<![a-z])de(?![a-z])|آلمان", re.I),
    "NL": re.compile(r"🇳🇱|netherlands|amsterdam|holland|(?<![a-z])nl(?![a-z])|هلند", re.I),
    "US": re.compile(r"🇺🇸|united states|america|(?<![a-z])us(?![a-z])|آمریکا|امریکا", re.I),
    "FI": re.compile(r"🇫🇮|finland|helsinki|(?<![a-z])fi(?![a-z])|فنلاند", re.I),
}
LINK_RE = re.compile(
    r"(?:vless|vmess|trojan|ss|hysteria2|hy2|tuic)://[^\s'\"<>\]\)]+",
    re.IGNORECASE,
)
UDP_PROTOS = {"hysteria2", "hy2", "tuic"}
OUT_DIR = os.environ.get("OUTPUT_DIR", ".")
MMDB = os.environ.get("GEOIP_MMDB", "Country.mmdb")
SINGBOX = os.environ.get("SINGBOX_BIN", "sing-box")
SKIP_REAL = os.environ.get("SKIP_REAL_TEST", "1") == "1"
TEST_URL = "https://www.gstatic.com/generate_204"
SPEED_URL = "https://speed.cloudflare.com/__down?bytes=2000000"


def log(*a):
    print(*a, flush=True)


def fetch(url, timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": "japan-sub/2.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "ignore")


def b64decode_loose(s):
    s = s.strip().replace("-", "+").replace("_", "/")
    s += "=" * (-len(s) % 4)
    return base64.b64decode(s).decode("utf-8", "ignore")


# ---------------------------------------------------------------- parsing

def parse_link(link):
    """Return dict or None. Keeps the raw link for re-emitting."""
    link = link.rstrip(".,;")
    proto = link.split("://", 1)[0].lower()
    try:
        if proto == "vmess":
            body = link.split("://", 1)[1].split("#", 1)[0]
            cfg = json.loads(b64decode_loose(body))
            host, port = str(cfg.get("add", "")), int(cfg.get("port", 0))
            if not host or not port:
                return None
            return {"proto": proto, "host": host, "port": port,
                    "vmess": cfg, "name": str(cfg.get("ps", "")),
                    "raw": link}
        u = urllib.parse.urlparse(link)
        host, port = u.hostname, u.port
        if not host or not port:
            return None
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        d = {"proto": proto, "host": host, "port": port, "params": q,
             "name": urllib.parse.unquote(u.fragment or ""), "raw": link,
             "user": urllib.parse.unquote(u.username or ""),
             "password": urllib.parse.unquote(u.password or "")}
        if proto == "ss":
            userinfo = urllib.parse.unquote(u.username or "")
            if u.password:
                d["method"], d["password"] = userinfo, d["password"]
            else:
                dec = b64decode_loose(userinfo)
                d["method"], _, d["password"] = dec.partition(":")
            if not d["method"] or not d["password"]:
                return None
        return d
    except Exception:
        return None


def link_key(d):
    raw = d["raw"].split("#", 1)[0]
    if d["proto"] == "vmess":
        cfg = dict(d["vmess"]); cfg.pop("ps", None)
        raw = json.dumps(cfg, sort_keys=True)
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def rename(d, new_name):
    if d["proto"] == "vmess":
        cfg = dict(d["vmess"]); cfg["ps"] = new_name
        body = base64.b64encode(
            json.dumps(cfg, ensure_ascii=False).encode()).decode()
        return "vmess://" + body
    base = d["raw"].split("#", 1)[0]
    return base + "#" + urllib.parse.quote(new_name)


def extract_links(text):
    found = LINK_RE.findall(html.unescape(text))
    if len(found) < 5:  # maybe the whole file is base64
        try:
            found = LINK_RE.findall(b64decode_loose(text))
        except Exception:
            pass
    return found


def fetch_telegram_channel(channel):
    """Recent config links from a public channel's web preview.

    Walks TELEGRAM_PAGES preview pages backwards with ?before=<id>.
    Returns (links, pages_ok). No account, token or joining needed.
    """
    links, pages_ok, before = [], 0, None
    for _ in range(TELEGRAM_PAGES):
        url = f"https://t.me/s/{channel}"
        if before:
            url += f"?before={before}"
        try:
            text = fetch(url, timeout=20)
        except Exception as e:
            log(f"telegram FAIL {channel}: {e}")
            break
        pages_ok += 1
        links.extend(extract_links(text))
        ids = [int(i) for i in re.findall(
            rf'data-post="{re.escape(channel)}/(\d+)"', text, re.I)]
        if not ids:
            break
        before = min(ids)
    return links, pages_ok


def collect():
    links, ok_sources = [], 0
    source_stats = {"github_ok": 0, "github_links": 0,
                    "telegram_ok": 0, "telegram_links": 0}
    for url in SOURCES:
        try:
            found = extract_links(fetch(url))
            links.extend(found)
            ok_sources += 1
            source_stats["github_ok"] += 1
            source_stats["github_links"] += len(found)
            log(f"source ok {len(found):6d}  {url.split('/')[4]}")
        except Exception as e:
            log(f"source FAIL {e}  {url}")
    with concurrent.futures.ThreadPoolExecutor(12) as ex:
        results = list(ex.map(fetch_telegram_channel, TELEGRAM_CHANNELS))
    for channel, (found, pages_ok) in zip(TELEGRAM_CHANNELS, results):
        if pages_ok:
            links.extend(found)
            ok_sources += 1
            source_stats["telegram_ok"] += 1
            source_stats["telegram_links"] += len(found)
            log(f"telegram ok {len(found):6d}  @{channel} ({pages_ok} pages)")
    parsed, seen = [], set()
    for link in links:
        d = parse_link(link)
        if not d:
            continue
        d["key"] = link_key(d)
        if d["key"] in seen:
            continue
        seen.add(d["key"])
        parsed.append(d)
    log(f"total links {len(links)} unique parsed {len(parsed)}")
    return parsed, ok_sources, source_stats


# ---------------------------------------------------------------- geo

def resolve(host):
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
        for fam, _, _, _, sockaddr in infos:
            if fam == socket.AF_INET:
                return sockaddr[0]
        return infos[0][4][0]
    except Exception:
        return None


def assign_countries(parsed):
    """Set d['country'] for target-country servers. Returns method."""
    hosts = sorted({d["host"] for d in parsed})
    log(f"resolving {len(hosts)} hosts ...")
    ip_of = {}
    with concurrent.futures.ThreadPoolExecutor(96) as ex:
        for host, ip in zip(hosts, ex.map(resolve, hosts)):
            if ip:
                ip_of[host] = ip
    for d in parsed:
        d["ip"] = ip_of.get(d["host"])

    reader = None
    if os.path.exists(MMDB):
        try:
            import maxminddb
            reader = maxminddb.open_database(MMDB)
        except Exception as e:
            log(f"mmdb unusable ({e}); falling back to ip-api")
    if reader:
        for d in parsed:
            d["country"] = None
            if d.get("ip"):
                try:
                    rec = reader.get(d["ip"]) or {}
                    code = (rec.get("country") or {}).get("iso_code") or \
                           (rec.get("registered_country") or {}).get("iso_code")
                    if code in COUNTRIES:
                        d["country"] = code
                except Exception:
                    pass
        return "geoip-mmdb"

    # Fallback (v1 route): remark-labelled candidates, ip-api verify.
    labelled = [d for d in parsed if d.get("ip") and any(
        rx.search(urllib.parse.unquote(d["raw"])) for rx in LABEL_RE.values())]
    ips = sorted({d["ip"] for d in labelled})
    country_of_ip = {}
    for i in range(0, len(ips), 100):
        batch = ips[i:i + 100]
        try:
            req = urllib.request.Request(
                "http://ip-api.com/batch?fields=query,countryCode",
                data=json.dumps(batch).encode(),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=20) as r:
                for row in json.loads(r.read()):
                    country_of_ip[row["query"]] = row.get("countryCode")
            time.sleep(1.5)
        except Exception as e:
            log(f"ip-api batch failed: {e}")
    for d in parsed:
        code = country_of_ip.get(d.get("ip"))
        d["country"] = code if code in COUNTRIES else None
    return "ip-api-fallback"


def verify_final_countries(final):
    """Cross-check finalists' IPs against ip-api.com.

    GeoIP decides the category; this second source only removes a
    finalist when it positively reports a different country. If the
    check itself is unavailable, finalists are kept as GeoIP found
    them, so an outage never empties a country list.
    """
    ips = sorted({d["ip"] for rows in final.values() for d in rows
                  if d.get("ip")})
    country_of_ip = {}
    for i in range(0, len(ips), 100):
        batch = ips[i:i + 100]
        try:
            req = urllib.request.Request(
                "http://ip-api.com/batch?fields=status,query,countryCode",
                data=json.dumps(batch).encode(),
                headers={"Content-Type": "application/json",
                         "User-Agent": "zargari-sub/2.1"})
            with urllib.request.urlopen(req, timeout=20) as r:
                for row in json.loads(r.read()):
                    if row.get("status") == "success":
                        country_of_ip[row["query"]] = row.get("countryCode")
        except Exception as e:
            log(f"final country cross-check unavailable: {e}")
            return final
    removed = 0
    for code, rows in final.items():
        kept = []
        for d in rows:
            checked = country_of_ip.get(d.get("ip"))
            if checked and checked != code:
                removed += 1
                log(f"country cross-check removed {code} candidate "
                    f"reported as {checked}")
                continue
            kept.append(d)
        final[code] = kept
    log(f"country cross-check: {len(country_of_ip)} IPs checked, "
        f"{removed} removed")
    return final


def tcp_test(d):
    if d["proto"] in UDP_PROTOS:
        d["tcp_ms"] = None
        return d
    t0 = time.time()
    try:
        with socket.create_connection((d["ip"] or d["host"], d["port"]),
                                      timeout=2.5):
            d["tcp_ms"] = int((time.time() - t0) * 1000)
    except Exception:
        d["tcp_ms"] = -1
    return d


# ------------------------------------------------------- sing-box outbound

def _tls_block(server_name, insecure=False, fingerprint="", reality=None,
               alpn=None):
    tls = {"enabled": True, "server_name": server_name or ""}
    if insecure:
        tls["insecure"] = True
    if alpn:
        tls["alpn"] = [a for a in alpn.split(",") if a]
    if reality and fingerprint not in ("chrome", "firefox", "safari",
                                       "edge", "ios", "android", "qq",
                                       "random", "randomized"):
        fingerprint = "chrome"  # sing-box requires uTLS for reality
    if fingerprint in ("chrome", "firefox", "safari", "edge", "ios",
                       "android", "qq", "random", "randomized"):
        tls["utls"] = {"enabled": True, "fingerprint": fingerprint}
    if reality:
        tls["reality"] = {"enabled": True,
                          "public_key": reality[0],
                          "short_id": reality[1]}
    return tls


def _transport(net, host, path):
    net = (net or "tcp").lower()
    if net == "ws":
        t = {"type": "ws", "path": path or "/"}
        if host:
            t["headers"] = {"Host": host}
        return t
    if net == "grpc":
        return {"type": "grpc", "service_name": (path or "").lstrip("/")}
    if net in ("h2", "http"):
        t = {"type": "http", "path": path or "/"}
        if host:
            t["host"] = [h for h in host.split(",") if h]
        return t
    if net == "httpupgrade":
        t = {"type": "httpupgrade", "path": path or "/"}
        if host:
            t["host"] = host
        return t
    return None  # tcp / unknown -> no transport block


def singbox_outbound(d, tag):
    """Convert a parsed link to a sing-box outbound, or None."""
    p, proto = d.get("params", {}), d["proto"]
    base = {"tag": tag, "server": d["host"], "server_port": d["port"]}
    try:
        if proto == "vmess":
            c = d["vmess"]
            net = str(c.get("net", "tcp")).lower()
            if net in ("kcp", "quic"):
                return None
            ob = {**base, "type": "vmess", "uuid": c["id"],
                  "security": c.get("scy") or "auto",
                  "alter_id": int(c.get("aid") or 0)}
            if str(c.get("tls", "")).lower() in ("tls", "reality"):
                ob["tls"] = _tls_block(c.get("sni") or c.get("host") or d["host"],
                                       fingerprint=c.get("fp", ""),
                                       alpn=c.get("alpn", ""))
            t = _transport(net, c.get("host", ""), c.get("path", ""))
            if t:
                ob["transport"] = t
            return ob
        if proto in ("vless", "trojan"):
            security = (p.get("security") or ("tls" if proto == "trojan"
                                              else "none")).lower()
            if (p.get("encryption") or "none") != "none":
                return None
            ob = {**base, "type": proto}
            if proto == "vless":
                ob["uuid"] = d["user"]
                if p.get("flow"):
                    ob["flow"] = p["flow"]
            else:
                ob["password"] = d["user"] or d["password"]
            if security in ("tls", "reality"):
                reality = None
                if security == "reality":
                    if not p.get("pbk"):
                        return None
                    reality = (p["pbk"], p.get("sid", ""))
                ob["tls"] = _tls_block(
                    p.get("sni") or p.get("host") or d["host"],
                    insecure=p.get("allowInsecure") in ("1", "true"),
                    fingerprint=p.get("fp", ""), reality=reality,
                    alpn=p.get("alpn", ""))
            t = _transport(p.get("type", "tcp"), p.get("host", ""),
                           p.get("path") or p.get("serviceName", ""))
            if t:
                ob["transport"] = t
            return ob
        if proto == "ss":
            ob = {**base, "type": "shadowsocks", "method": d["method"],
                  "password": d["password"]}
            plugin = p.get("plugin", "")
            if plugin:
                name, _, opts = plugin.partition(";")
                if name not in ("obfs-local", "v2ray-plugin"):
                    return None
                ob["plugin"] = name
                ob["plugin_opts"] = opts
            return ob
        if proto in ("hysteria2", "hy2"):
            ob = {**base, "type": "hysteria2",
                  "password": d["user"] or d["password"],
                  "tls": _tls_block(p.get("sni") or d["host"],
                                    insecure=p.get("insecure") in ("1", "true"))}
            if p.get("obfs"):
                ob["obfs"] = {"type": p["obfs"],
                              "password": p.get("obfs-password", "")}
            return ob
        if proto == "tuic":
            ob = {**base, "type": "tuic", "uuid": d["user"],
                  "password": d["password"],
                  "congestion_control": p.get("congestion_control", "bbr"),
                  "udp_relay_mode": p.get("udp_relay_mode", "native"),
                  "tls": _tls_block(p.get("sni") or d["host"],
                                    insecure=p.get("allow_insecure") in ("1", "true"),
                                    alpn=p.get("alpn", "h3"))}
            return ob
    except Exception:
        return None
    return None


# ---------------------------------------------------------------- real test

def _curl_through(port, url, max_time, want_speed=False):
    cmd = ["curl", "-s", "-o", "/dev/null", "--max-time", str(max_time),
           "--socks5-hostname", f"127.0.0.1:{port}",
           "-w", "%{http_code} %{time_total} %{speed_download}", url]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True,
                             timeout=max_time + 5).stdout.split()
        code, secs, speed = int(out[0]), float(out[1]), float(out[2])
        if want_speed:
            return speed * 8 / 1e6 if code == 200 and speed > 0 else None
        return int(secs * 1000) if code in (200, 204) else None
    except Exception:
        return None



def _run_batch(batch):
    """Run one sing-box batch; return True if it started and tested.
    On start failure with >1 candidate, bisect so one bad outbound
    only sinks itself."""
    inbounds, outbounds, rules = [], [], []
    for j, (i, d, ob) in enumerate(batch):
        port = 21000 + j
        d["_test_port"] = port
        inbounds.append({"type": "socks", "tag": f"in-{j}",
                         "listen": "127.0.0.1", "listen_port": port})
        outbounds.append(ob)
        rules.append({"inbound": [f"in-{j}"], "outbound": ob["tag"]})
    cfg = {"log": {"level": "error"}, "inbounds": inbounds,
           "outbounds": outbounds,
           "route": {"rules": rules, "final": outbounds[0]["tag"]}}
    cfg_path = os.path.join(OUT_DIR, "_test_config.json")
    with open(cfg_path, "w") as f:
        json.dump(cfg, f)
    err_path = os.path.join(OUT_DIR, "_test_err.log")
    with open(err_path, "w") as err:
        proc = subprocess.Popen([SINGBOX, "run", "-c", cfg_path],
                                stdout=subprocess.DEVNULL, stderr=err)
    time.sleep(2.0)
    if proc.poll() is not None:
        try:
            tail = open(err_path).read().strip().splitlines()[-1:]
        except Exception:
            tail = []
        if len(batch) > 1:
            mid = len(batch) // 2
            return _run_batch(batch[:mid]) or _run_batch(batch[mid:])
        log(f"sing-box rejected one outbound: {tail}")
        return False
    try:
        with concurrent.futures.ThreadPoolExecutor(30) as ex:
            results = list(ex.map(
                lambda d: _curl_through(d["_test_port"], TEST_URL, 8),
                [d for _, d, _ in batch]))
        for (_, d, _), ms in zip(batch, results):
            d["real_ms"] = ms
        passed = sorted([d for _, d, _ in batch if d["real_ms"]],
                        key=lambda d: d["real_ms"])[:25]
        if passed:
            with concurrent.futures.ThreadPoolExecutor(8) as ex:
                speeds = list(ex.map(
                    lambda d: _curl_through(d["_test_port"], SPEED_URL,
                                            12, want_speed=True),
                    passed))
            for d, mbps in zip(passed, speeds):
                d["mbps"] = round(mbps, 1) if mbps else None
        return True
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


def real_test(candidates):
    """Start sing-box with one SOCKS inbound per candidate and curl
    through each. Sets d['real_ms'] (None = failed/untested)."""
    for d in candidates:
        d["real_ms"], d["mbps"] = None, None
    if SKIP_REAL or not candidates:
        return False
    usable = []
    for i, d in enumerate(candidates):
        ob = singbox_outbound(d, f"out-{i}")
        if ob:
            usable.append((i, d, ob))
    if not usable:
        return False
    tested_any = False
    for start in range(0, len(usable), 60):
        try:
            if _run_batch(usable[start:start + 60]):
                tested_any = True
        except FileNotFoundError:
            log("sing-box binary not found; TCP ranking only")
            return False
    for junk in ("_test_config.json", "_test_err.log"):
        try:
            os.remove(os.path.join(OUT_DIR, junk))
        except OSError:
            pass
    return tested_any


# ------------------------------------------------------------- clash output

def clash_proxy(d, name):
    p, proto = d.get("params", {}), d["proto"]
    base = {"name": name, "server": d["host"], "port": d["port"], "udp": True}
    try:
        if proto == "vmess":
            c = d["vmess"]
            net = str(c.get("net", "tcp")).lower()
            if net in ("kcp", "quic"):
                return None
            ob = {**base, "type": "vmess", "uuid": c["id"],
                  "alterId": int(c.get("aid") or 0),
                  "cipher": c.get("scy") or "auto", "network": net}
            if str(c.get("tls", "")).lower() in ("tls", "reality"):
                ob["tls"] = True
                ob["servername"] = c.get("sni") or c.get("host") or d["host"]
            if c.get("fp"):
                ob["client-fingerprint"] = c["fp"]
            _clash_transport(ob, net, c.get("host", ""), c.get("path", ""))
            return ob
        if proto in ("vless", "trojan"):
            security = (p.get("security") or ("tls" if proto == "trojan"
                                              else "none")).lower()
            net = (p.get("type") or "tcp").lower()
            ob = {**base, "type": proto, "network": net}
            if proto == "vless":
                ob["uuid"] = d["user"]
                if p.get("flow"):
                    ob["flow"] = p["flow"]
            else:
                ob["password"] = d["user"] or d["password"]
            if security in ("tls", "reality"):
                ob["tls"] = True
                ob["servername"] = p.get("sni") or p.get("host") or d["host"]
                if p.get("allowInsecure") in ("1", "true"):
                    ob["skip-cert-verify"] = True
                if p.get("fp"):
                    ob["client-fingerprint"] = p["fp"]
                if security == "reality" and p.get("pbk"):
                    ob["reality-opts"] = {"public-key": p["pbk"],
                                          "short-id": p.get("sid", "")}
            _clash_transport(ob, net, p.get("host", ""),
                             p.get("path") or p.get("serviceName", ""))
            return ob
        if proto == "ss":
            ob = {**base, "type": "ss", "cipher": d["method"],
                  "password": d["password"]}
            plugin = p.get("plugin", "")
            if plugin:
                pname, _, opts = plugin.partition(";")
                kv = dict(kv.split("=", 1) for kv in opts.split(";")
                          if "=" in kv)
                if pname == "obfs-local":
                    ob["plugin"] = "obfs"
                    ob["plugin-opts"] = {"mode": kv.get("obfs", "http"),
                                         "host": kv.get("obfs-host", "")}
                elif pname == "v2ray-plugin":
                    ob["plugin"] = "v2ray-plugin"
                    ob["plugin-opts"] = {
                        "mode": kv.get("mode", "websocket"),
                        "host": kv.get("host", ""), "path": kv.get("path", "/"),
                        "tls": "tls" in opts.split(";")}
            return ob
        if proto in ("hysteria2", "hy2"):
            ob = {**base, "type": "hysteria2",
                  "password": d["user"] or d["password"],
                  "sni": p.get("sni") or d["host"]}
            if p.get("insecure") in ("1", "true"):
                ob["skip-cert-verify"] = True
            if p.get("obfs"):
                ob["obfs"] = p["obfs"]
                ob["obfs-password"] = p.get("obfs-password", "")
            return ob
        if proto == "tuic":
            ob = {**base, "type": "tuic", "uuid": d["user"],
                  "password": d["password"],
                  "sni": p.get("sni") or d["host"],
                  "congestion-controller": p.get("congestion_control", "bbr"),
                  "udp-relay-mode": p.get("udp_relay_mode", "native")}
            if p.get("allow_insecure") in ("1", "true"):
                ob["skip-cert-verify"] = True
            if p.get("alpn"):
                ob["alpn"] = [a for a in p["alpn"].split(",") if a]
            return ob
    except Exception:
        return None
    return None


def _clash_transport(ob, net, host, path):
    if net == "ws":
        ob["ws-opts"] = {"path": path or "/"}
        if host:
            ob["ws-opts"]["headers"] = {"Host": host}
    elif net == "grpc":
        ob["grpc-opts"] = {"grpc-service-name": (path or "").lstrip("/")}
    elif net in ("h2", "http"):
        ob["h2-opts"] = {"path": path or "/",
                         "host": [h for h in host.split(",") if h]}


# ------------------------------------------------------------------- main

def load_history():
    path = os.path.join(OUT_DIR, "history.json")
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return {}


def stars(ok_count):
    if ok_count >= 12:
        return "★★★"
    if ok_count >= 5:
        return "★★"
    if ok_count >= 2:
        return "★"
    return ""


def proto_bonus(d):
    """Modern, censorship-resistant protocols rank higher: they are
    far more likely to actually connect from Iran than plain
    ss/vmess, whatever the runner-side latency says."""
    proto, p = d["proto"], d.get("params", {})
    if proto == "vless":
        sec = (p.get("security") or "none").lower()
        if sec == "reality":
            return 70
        if sec == "tls":
            return 50
        return 25
    if proto in ("hysteria2", "hy2"):
        return 50
    if proto == "tuic":
        return 35
    if proto == "trojan":
        return 15
    if proto == "vmess":
        return 0
    return -15  # ss


GOOD_SNI = ("apple.com", "microsoft.com", "google.com", "yahoo.com",
            "amazon.com", "samsung.com", "icloud.com", "bing.com",
            "office.com", "live.com", "mozilla.org", "wikipedia.org")
BAD_SNI = ("fuck", "rkn", "workers.dev", "pages.dev", "cloudflare.com",
           ".cc.cd", "trycloudflare")
CF_PORTS = {8443, 2053, 2083, 2087, 2096, 8080, 8880}


def iran_bonus(d):
    """Mokhaberat/Iran DPI reality: port 443 with a believable SNI
    connects; odd ports and junk SNIs (fuck.rkn, workers.dev,
    cloudflare.com) get filtered even when the GitHub runner test
    passes. Rank for Iran, not for the runner."""
    p = d.get("params", {})
    s = 0
    if d["port"] == 443:
        s += 25
    elif d["port"] in CF_PORTS:
        s += 8
    else:
        s -= 20
    sni = (p.get("sni") or p.get("host") or "").lower()
    if any(b in sni for b in BAD_SNI) or sni.endswith(".ir"):
        s -= 45
    elif any(sni == g or sni.endswith("." + g) for g in GOOD_SNI):
        s += 20
    elif not sni and (p.get("security") or "").lower() == "reality":
        s -= 10
    if (p.get("type") or "").lower() == "xhttp":
        s -= 20  # spotty client support in Karing
    return s


def score(d, history):
    ms = d.get("real_ms") or d.get("tcp_ms") or 9999
    s = 1000.0 / (1 + ms / 80.0) + proto_bonus(d) + iran_bonus(d)
    if d.get("mbps"):
        s += min(35.0, d["mbps"] * 1.2)
    s += min(25.0, history.get(d["key"], {}).get("ok", 0) * 2.5)
    if d.get("real_ms"):
        s += 40  # proven working beats merely reachable
    if d.get("iran_ms"):
        s += 200  # answered TCP from inside Iran (Mokhaberat probe)
        s += 1000.0 / (1 + d["iran_ms"] / 80.0) * 0.5
    elif d.get("iran_ms") == 0:
        s -= 200  # tested from Iran, no answer: filtered/dead there
    return s


def iran_test(rows, max_tests=100):
    """TCP-connect test from INSIDE Iran via Globalping's free
    probes (AS58224 = Iran Telecommunication Company / Mokhaberat).
    The GitHub runner test only proves a server works abroad;
    Amir's point: what matters is answering from Iran. Sets
    d['iran_ms'] (avg ms) or 0 (no answer). Best-effort: any API
    failure leaves rows untouched."""
    if os.environ.get("GLOBALPING", "1") == "0":
        return 0, 0
    rows = sorted(rows, key=lambda d: -score(d, {}))
    endpoints = {}
    for d in rows:
        endpoints.setdefault((d["ip"] or d["host"], d["port"]), []).append(d)
    targets = list(endpoints.items())[:max_tests]
    try:
        with urllib.request.urlopen(
                "https://api.globalping.io/v1/limits", timeout=15) as r:
            remaining = json.load(r)["rateLimit"]["measurements"][
                "create"]["remaining"]
        targets = targets[:max(0, remaining - 10)]
    except Exception as e:
        log(f"globalping limits check failed: {e}")
    if not targets:
        log("globalping: no budget/targets, skipping Iran test")
        return 0, 0

    def one(item):
        (host, port), ds = item
        body = json.dumps({
            "type": "ping", "target": host,
            "locations": [{"magic": "AS58224"}], "limit": 1,
            "measurementOptions": {"protocol": "TCP", "port": port,
                                   "packets": 2}}).encode()
        req = urllib.request.Request(
            "https://api.globalping.io/v1/measurements", data=body,
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            mid = json.load(r)["id"]
        for _ in range(20):
            time.sleep(2)
            with urllib.request.urlopen(
                    f"https://api.globalping.io/v1/measurements/{mid}",
                    timeout=30) as r:
                m = json.load(r)
            if m["status"] == "finished":
                stats = m["results"][0]["result"].get("stats", {})
                avg = stats.get("avg")
                for d in ds:
                    d["iran_ms"] = int(avg) if avg else 0
                return bool(avg)
        return False

    done = ok = 0
    with concurrent.futures.ThreadPoolExecutor(12) as ex:
        for fut in concurrent.futures.as_completed(
                [ex.submit(one, t) for t in targets]):
            done += 1
            try:
                ok += bool(fut.result())
            except Exception:
                pass
    log(f"iran test (Mokhaberat probe): {ok}/{done} answered")
    return ok, done


def display_name(d, idx, history):
    flag = COUNTRIES[d["country"]][0]
    parts = [f"{flag} {d['country']}-{idx:02d}", d["proto"]]
    ms = d.get("iran_ms") or d.get("real_ms") or d.get("tcp_ms")
    if ms and ms > 0:
        parts.append(f"{ms}ms")
    if d.get("mbps"):
        parts.append(f"{d['mbps']:.0f}Mbps")
    st = stars(history.get(d["key"], {}).get("ok", 0))
    if st:
        parts.append(st)
    return " | ".join(parts)


def write_outputs(final, history, stats):
    os.makedirs(OUT_DIR, exist_ok=True)
    named = {}  # country -> [(d, name, link)]
    for code in COUNTRIES:
        rows = []
        for i, d in enumerate(final.get(code, []), 1):
            name = display_name(d, i, history)
            rows.append((d, name, rename(d, name)))
        named[code] = rows

    def write_sub(fname, rows):
        plain = "\n".join(link for _, _, link in rows)
        with open(os.path.join(OUT_DIR, fname), "w") as f:
            f.write(base64.b64encode(plain.encode()).decode() + "\n")

    all_rows = [r for code in COUNTRIES for r in named[code]]
    # Main link = best mix of ALL countries (JP-only died on
    # Mokhaberat: filtered Linode ranges + long route). Wide list,
    # max 2 per IP, Karing AUTO picks what connects from Iran.
    mixed = sorted(all_rows, key=lambda r: -score(r[0], history))
    picked, per_ip = [], {}
    for r in mixed:
        ip = r[0]["ip"] or r[0]["host"]
        if per_ip.get(ip, 0) >= 2:
            continue
        per_ip[ip] = per_ip.get(ip, 0) + 1
        picked.append(r)
        if len(picked) >= 80:
            break
    write_sub("sub.txt", picked)
    with open(os.path.join(OUT_DIR, "sub_plain.txt"), "w") as f:
        f.write("\n".join(link for _, _, link in picked) + "\n")
    write_sub("sub_all.txt", all_rows)
    for code in COUNTRIES:
        if code != "JP":
            write_sub(f"sub_{code.lower()}.txt", named[code])

    # Clash / Mihomo
    try:
        import yaml
        proxies, groups = [], []
        for code in COUNTRIES:
            names = []
            for d, name, _ in named[code]:
                ob = clash_proxy(d, name)
                if ob:
                    proxies.append(ob)
                    names.append(name)
            if names:
                groups.append({"name": f"{COUNTRIES[code][0]} {code}",
                               "type": "url-test", "proxies": names,
                               "url": "http://www.gstatic.com/generate_204",
                               "interval": 300})
        all_names = [p["name"] for p in proxies]
        clash = {
            "mixed-port": 7890, "allow-lan": False, "mode": "rule",
            "log-level": "info", "ipv6": False,
            "dns": {"enable": True, "enhanced-mode": "fake-ip",
                    "ipv6": False, "respect-rules": True,
                    "nameserver": ["https://dns.google/dns-query",
                                   "https://cloudflare-dns.com/dns-query"],
                    "proxy-server-nameserver": ["https://dns.google/dns-query"]},
            "proxies": proxies,
            "proxy-groups": [
                {"name": "AUTO", "type": "url-test", "proxies": all_names,
                 "url": "http://www.gstatic.com/generate_204",
                 "interval": 300},
                {"name": "PROXY", "type": "select",
                 "proxies": ["AUTO"] + [g["name"] for g in groups]},
            ] + groups,
            "rules": ["MATCH,PROXY"],
        }
        with open(os.path.join(OUT_DIR, "clash.yaml"), "w") as f:
            yaml.safe_dump(clash, f, allow_unicode=True, sort_keys=False)
    except Exception as e:
        log(f"clash.yaml skipped: {e}")

    # sing-box
    outbounds, tags = [], []
    for d, name, _ in all_rows:
        ob = singbox_outbound(d, name)
        if ob:
            outbounds.append(ob)
            tags.append(name)
    if tags:
        singbox = {
            "log": {"level": "info"},
            "dns": {"servers": [{"type": "https", "tag": "remote",
                                 "server": "dns.google",
                                 "detour": "PROXY"}],
                    "final": "remote"},
            "inbounds": [{"type": "socks", "tag": "socks-in",
                          "listen": "127.0.0.1", "listen_port": 2080}],
            "outbounds": [
                {"type": "selector", "tag": "PROXY",
                 "outbounds": ["AUTO"] + tags, "default": "AUTO"},
                {"type": "urltest", "tag": "AUTO", "outbounds": tags,
                 "url": TEST_URL, "interval": "30s", "tolerance": 50},
            ] + outbounds,
            "route": {"final": "PROXY", "auto_detect_interface": True},
        }
        with open(os.path.join(OUT_DIR, "singbox.json"), "w") as f:
            json.dump(singbox, f, ensure_ascii=False, indent=1)

    with open(os.path.join(OUT_DIR, "stats.json"), "w") as f:
        json.dump(stats, f, ensure_ascii=False, indent=1)
    with open(os.path.join(OUT_DIR, "history.json"), "w") as f:
        json.dump(history, f, ensure_ascii=False)


def main():
    t0 = time.time()
    parsed, ok_sources, source_stats = collect()
    method = assign_countries(parsed)
    by_country = {c: [d for d in parsed if d.get("country") == c]
                  for c in COUNTRIES}
    log("geo method:", method,
        {c: len(v) for c, v in by_country.items()})

    candidates = [d for v in by_country.values() for d in v]
    with concurrent.futures.ThreadPoolExecutor(160) as ex:
        list(ex.map(tcp_test, candidates))
    reachable = [d for d in candidates
                 if d["tcp_ms"] is None or d["tcp_ms"] > 0]
    log(f"tcp reachable {len(reachable)}/{len(candidates)}")

    history = load_history()
    to_test = []
    for code, (_, cap, test_n) in COUNTRIES.items():
        rows = [d for d in reachable if d["country"] == code]
        rows = [d for d in rows
                if d["tcp_ms"] is None or d["tcp_ms"] <= MAX_TCP_MS]
        rows.sort(key=lambda d: (-(proto_bonus(d) + iran_bonus(d)),
                                 d["tcp_ms"] if d["tcp_ms"] else 250,
                                 -history.get(d["key"], {}).get("ok", 0)))
        to_test.extend(rows[:test_n])
    log(f"real-testing {len(to_test)} candidates ...")
    did_real = real_test(to_test)
    passed = [d for d in to_test if d.get("real_ms")]
    log(f"real test: {len(passed)}/{len(to_test)} passed"
        if did_real else "real test skipped/unavailable")
    if did_real and len(passed) < max(3, len(to_test) * 0.02):
        # Almost nothing passed: the test path itself is broken
        # (e.g. runner egress blocked), not every server. Fall back
        # to TCP ranking instead of publishing an empty list.
        log("real-test pass rate implausibly low; ignoring real test")
        did_real = False
        for d in to_test:
            d["real_ms"], d["mbps"] = None, None
        passed = []

    now = datetime.now(timezone.utc).isoformat()
    if did_real:
        for d in to_test:
            h = history.setdefault(d["key"], {"ok": 0, "fail": 0})
            if d.get("real_ms"):
                h["ok"] = h.get("ok", 0) + 1
                h["last_ok"] = now
                h["avg_ms"] = int((h.get("avg_ms", d["real_ms"]) * 2
                                   + d["real_ms"]) / 3)
            else:
                h["fail"] = h.get("fail", 0) + 1
            h["country"] = d["country"]
            h["seen"] = now
        # prune stale / cap size
        cutoff = time.time() - 21 * 86400
        history = {k: v for k, v in history.items()
                   if v.get("seen", "") >=
                   datetime.fromtimestamp(cutoff, timezone.utc).isoformat()}
        if len(history) > 6000:
            history = dict(sorted(history.items(),
                                  key=lambda kv: kv[1].get("seen", ""),
                                  reverse=True)[:6000])

    final = {}
    for code, (_, cap, _) in COUNTRIES.items():
        rows = [d for d in reachable if d["country"] == code]
        if did_real:
            proven = [d for d in rows if d.get("real_ms")]
            fast = [d for d in proven if d["real_ms"] <= MAX_REAL_MS]
            if len(fast) >= 5:
                proven = fast  # slow proven servers stay out entirely
            else:
                proven = [d for d in proven
                          if d["real_ms"] <= RELAXED_REAL_MS] or proven
            # proven servers first; fill with TCP-only only if scarce
            rows = proven if len(proven) >= min(cap, 10) else \
                proven + [d for d in rows if d not in proven
                          and d not in to_test]
        rows.sort(key=lambda d: -score(d, history))
        # IP diversity: one filtered IP must not kill half the list
        # (Mokhaberat blocks whole ranges). Max 2 per IP, 4 per /24;
        # relax only if the country would end up nearly empty.
        picked, per_ip, per_net = [], {}, {}
        for strict in (True, False):
            for d in rows:
                if d in picked:
                    continue
                ip = d["ip"] or d["host"]
                net = ".".join(ip.split(".")[:3]) if ip.count(".") == 3 \
                    else ip
                if strict and (per_ip.get(ip, 0) >= 2
                               or per_net.get(net, 0) >= 4):
                    continue
                per_ip[ip] = per_ip.get(ip, 0) + 1
                per_net[net] = per_net.get(net, 0) + 1
                picked.append(d)
                if len(picked) >= cap + 15:  # spares for cross-check
                    break
            if len(picked) >= min(cap, 10):
                break
        final[code] = picked
    final = verify_final_countries(final)
    if did_real:
        # Second verification: finalists must pass the real test twice.
        # Free public servers die fast; one pass in the runner does not
        # mean the server still works minutes later for Amir.
        all_final = [d for rows in final.values() for d in rows]
        first_ms = {id(d): d.get("real_ms") for d in all_final}
        log(f"re-testing {len(all_final)} finalists ...")
        real_test(all_final)
        for code, (_, cap, _) in COUNTRIES.items():
            rows = final.get(code, [])
            twice = [d for d in rows if d.get("real_ms")]
            log(f"finalist retest {code}: {len(twice)}/{len(rows)} passed twice")
            if len(twice) >= 5:
                for d in twice:
                    d["real_ms"] = int((first_ms[id(d)] + d["real_ms"]) / 2) \
                        if first_ms[id(d)] else d["real_ms"]
                final[code] = twice
            else:
                for d in rows:
                    d["real_ms"] = first_ms[id(d)]
    # Iran-side TCP test of the finalists from a Mokhaberat probe;
    # servers answering from Iran rank first, silent ones sink but
    # stay in the wide list (probe is one network, not all Iran).
    iran_ok, iran_done = 0, 0  # Iran probe scan removed at Amir request
    for code, (_, cap, _) in COUNTRIES.items():
        rows = sorted(final.get(code, []),
                      key=lambda d: -score(d, history))
        final[code] = rows[:cap]

    stats = {
        "updated_at": now,
        "geo_method": method,
        "real_test": did_real,
        "sources_ok": ok_sources,
        "sources": source_stats,
        "links_parsed": len(parsed),
        "candidates": {c: len(v) for c, v in by_country.items()},
        "tested": len(to_test),
        "iran_tested": iran_done,
        "iran_ok": iran_ok,
        "passed": len(passed),
        "servers": {c: len(v) for c, v in final.items()},
        "protocols": {},
        "runtime_sec": int(time.time() - t0),
    }
    for rows in final.values():
        for d in rows:
            stats["protocols"][d["proto"]] = \
                stats["protocols"].get(d["proto"], 0) + 1
    write_outputs(final, history, stats)
    log("done", json.dumps(stats, ensure_ascii=False))


if __name__ == "__main__":
    main()
