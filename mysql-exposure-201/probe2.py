#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Read-only second-pass probe of 192.168.0.201
  - definitive TCP port list (retries inconclusive local results)
  - service identification: one HTTP GET per web-ish port, Redis PING (+INFO if open),
    AMQP protocol-header handshake, Ollama /api/tags
  - MySQL auth enforcement: ONE anonymous probe on 3306 (empty user + empty password)
    and ONE fabricated-user probe on 13306 - no real credentials are ever tried
  - source-address reachability retest
Nothing is written on the target; no SQL is executed; no passwords are guessed.
"""
import concurrent.futures as cf
import json
import os
import re
import socket
import ssl
import struct
import subprocess
import time

HOST = "192.168.0.201"
OUTDIR = os.path.dirname(os.path.abspath(__file__))
REFUSED = {61, 111}  # ECONNREFUSED on Linux/macOS
NON_HTTP = {22, 111, 139, 445, 2049, 3306, 4369, 5666, 5667, 6379, 5672, 25672, 13306}


# ---------------- TCP scan ----------------
def rc_connect(port, t=0.8, src=None):
    s = socket.socket()
    s.settimeout(t)
    try:
        if src:
            s.bind((src, 0))
        return s.connect_ex((HOST, port))
    except OSError as e:
        return e.errno or -1
    finally:
        s.close()


def scan_pass(ports, workers, t):
    out = {}
    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        for p, rc in ex.map(lambda p: (p, rc_connect(p, t)), ports, chunksize=32):
            out[p] = rc
    return out


def full_scan():
    res = scan_pass(range(1, 65536), 120, 0.8)
    retried = 0
    for _ in range(3):
        incon = [p for p, rc in res.items() if rc not in (0,) + tuple(REFUSED)]
        if not incon:
            break
        retried += len(incon)
        res.update(scan_pass(incon, 16, 2.0))
    opened = sorted(p for p, rc in res.items() if rc == 0)
    still = sorted(p for p, rc in res.items() if rc not in (0,) + tuple(REFUSED))
    return opened, still, retried


# ---------------- HTTP ----------------
def http_get_raw(port, path="/", https=False, timeout=4.0):
    try:
        if https:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            raw = socket.create_connection((HOST, port), timeout)
            raw.settimeout(timeout)
            s = ctx.wrap_socket(raw, server_hostname=HOST)
        else:
            s = socket.create_connection((HOST, port), timeout)
            s.settimeout(timeout)
        req = ("GET %s HTTP/1.1\r\nHost: %s:%d\r\nUser-Agent: read-only-exposure-check/1.0\r\n"
               "Accept: */*\r\nConnection: close\r\n\r\n" % (path, HOST, port)).encode()
        s.sendall(req)
        data = b""
        try:
            while len(data) < 16384:
                c = s.recv(4096)
                if not c:
                    break
                data += c
        except socket.timeout:
            pass
        s.close()
        return data.decode("latin1", "replace")
    except Exception as e:
        return None


def http_probe(port):
    schemes = ["https", "http"] if port in (443, 8443) else ["http", "https"]
    last = "no response"
    for sch in schemes:
        text = http_get_raw(port, "/", https=(sch == "https"))
        if text and text.startswith("HTTP/"):
            head, _, body = text.partition("\r\n\r\n")
            lines = head.split("\r\n")
            headers = {}
            for ln in lines[1:]:
                if ":" in ln:
                    k, v = ln.split(":", 1)
                    headers[k.strip().lower()] = v.strip()
            m = re.search(r"<title[^>]*>(.*?)</title>", body, re.I | re.S)
            return {"scheme": sch, "status": lines[0], "server": headers.get("server", ""),
                    "content_type": headers.get("content-type", ""),
                    "title": (m.group(1).strip()[:120] if m else ""),
                    "body_head": re.sub(r"\s+", " ", body[:200]).strip()}
        last = "no HTTP response"
    return {"error": last}


# ---------------- Redis ----------------
def redis_probe():
    try:
        s = socket.create_connection((HOST, 6379), 3)
        s.settimeout(3)
        s.sendall(b"PING\r\n")
        line = s.recv(256)
        out = {"ping_reply": line.decode("latin1", "replace").strip()}
        if line.startswith(b"+PONG"):
            out["auth_required"] = False
            s.sendall(b"INFO server\r\n")
            data = b""
            try:
                while len(data) < 8192:
                    c = s.recv(4096)
                    if not c:
                        break
                    data += c
            except socket.timeout:
                pass
            m = re.search(rb"redis_version:([\w.\-]+)", data)
            out["redis_version"] = m.group(1).decode() if m else None
        else:
            out["auth_required"] = line.startswith(b"-NOAUTH")
        s.close()
        return out
    except Exception as e:
        return {"error": repr(e)}


# ---------------- AMQP (RabbitMQ) ----------------
def amqp_probe(port=5672):
    try:
        s = socket.create_connection((HOST, port), 3)
        s.settimeout(3)
        s.sendall(b"AMQP\x00\x00\x09\x01")
        data = s.recv(2048)
        info = {"raw_len": len(data)}
        if len(data) > 10:
            info["class_method"] = (data[7] << 8) | data[8]
            info["protocol_version"] = "%d-%d" % (data[9], data[10])
        info["sasl_mechanisms"] = [m.decode() for m in (b"PLAIN", b"AMQPLAIN", b"EXTERNAL", b"RABBIT-CR-DEMO") if m in data]
        s.close()
        return info
    except Exception as e:
        return {"error": repr(e)}


# ---------------- MySQL handshake / auth enforcement ----------------
def _recvn(s, n):
    b = b""
    while len(b) < n:
        c = s.recv(n - len(b))
        if not c:
            raise ConnectionError("closed")
        b += c
    return b


def _read_pkt(s):
    h = _recvn(s, 4)
    ln = h[0] | (h[1] << 8) | (h[2] << 16)
    return h[3], (_recvn(s, ln) if ln else b"")


def _write_pkt(s, payload, seq):
    ln = len(payload)
    s.sendall(bytes((ln & 255, (ln >> 8) & 255, (ln >> 16) & 255, seq & 255)) + payload)


def _parse_greeting(p):
    pos = 1
    end = p.index(b"\x00", pos)
    ver = p[pos:end].decode("latin1")
    pos = end + 1 + 4 + 8 + 1
    cap_lo = struct.unpack_from("<H", p, pos)[0]
    pos += 2 + 1 + 2
    cap_hi = struct.unpack_from("<H", p, pos)[0]
    pos += 2
    caps = cap_lo | (cap_hi << 16)
    pos += 1 + 10
    plugin = ""
    if caps & 0x80000:
        if caps & 0x8000:
            pos += 13
        e = p.find(b"\x00", pos)
        plugin = p[pos:(e if e != -1 else len(p))].decode("latin1", "replace")
    return {"version": ver, "caps_hex": "0x%08x" % caps, "auth_plugin": plugin,
            "tls_supported": bool(caps & 0x800)}


def mysql_try(port, user, password, label):
    try:
        s = socket.create_connection((HOST, port), 5)
        s.settimeout(5)
        seq, g = _read_pkt(s)
        info = _parse_greeting(g)
        caps = 0x1 | 0x200 | 0x2000 | 0x8000 | 0x80000
        resp = struct.pack("<I", caps) + struct.pack("<I", 16777216) + bytes((33,)) + b"\x00" * 23
        resp += user + b"\x00" + bytes((len(password),)) + password
        resp += info["auth_plugin"].encode("latin1") + b"\x00"
        _write_pkt(s, resp, seq + 1)
        _, rp = _read_pkt(s)
        tag = rp[0]
        if tag == 0xFF:
            code = struct.unpack_from("<H", rp, 1)[0]
            out = {"result": "ERR", "error_code": code, "message": rp[9:].decode("latin1", "replace")}
        elif tag == 0x00:
            out = {"result": "OK", "note": "LOGIN SUCCEEDED - investigate immediately"}
        elif tag == 0xFE:
            out = {"result": "AUTH_SWITCH_REQUEST"}
        elif tag == 0x01:
            out = {"result": "AUTH_MORE_DATA"}
        else:
            out = {"result": "UNKNOWN 0x%02x" % tag}
        s.close()
        return {"label": label, "port": port, "greeting": info, "response": out}
    except Exception as e:
        return {"label": label, "port": port, "error": repr(e)}


# ---------------- source reachability ----------------
def source_retest():
    ips = []
    try:
        out = subprocess.run(["ip", "-4", "-o", "addr"], capture_output=True, text=True, timeout=5).stdout
        for m in re.finditer(r"inet (\d+\.\d+\.\d+\.\d+)", out):
            ip = m.group(1)
            if not ip.startswith("127."):
                ips.append(ip)
    except Exception:
        pass
    res = []
    for ip in sorted(set(ips)):
        rcs = [rc_connect(3306, 3.0, src=ip) for _ in range(2)]
        res.append({"src": ip, "rcs": rcs, "connect_ok": 0 in rcs})
    return res


def main():
    t0 = time.time()
    report = {"target": HOST, "time_utc": time.strftime("%Y-%m-%d %H:%M:%SZ", time.gmtime())}
    opened, still, retried = full_scan()
    report["open_ports"] = opened
    report["open_count"] = len(opened)
    report["inconclusive_ports"] = still
    report["retried_connections"] = retried
    report["scan_seconds"] = round(time.time() - t0, 1)

    http = {}
    with cf.ThreadPoolExecutor(max_workers=16) as ex:
        for p, r in ex.map(lambda p: (p, http_probe(p)), [p for p in opened if p not in NON_HTTP]):
            http[str(p)] = r
    report["http_probes"] = http

    if 6379 in opened:
        report["redis"] = redis_probe()
    if 5672 in opened:
        report["amqp_5672"] = amqp_probe(5672)
    if 11434 in opened:
        report["ollama_tags"] = (http_get_raw(11434, "/api/tags") or "")[:1500]

    report["mysql_3306_anonymous_probe"] = mysql_try(
        3306, b"", b"", "anonymous: empty username + empty password (single attempt)")
    if 13306 in opened:
        report["mysql_13306_fabricated_probe"] = mysql_try(
            13306, b"exposure_probe_zz9", b"", "fabricated username + empty password (single attempt)")

    report["source_retest"] = source_retest()
    txt = json.dumps(report, indent=2, ensure_ascii=False)
    print(txt)
    with open(os.path.join(OUTDIR, "probe2_report.json"), "w") as f:
        f.write(txt)


if __name__ == "__main__":
    main()
