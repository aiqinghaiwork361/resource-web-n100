#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Read-only TCP connect scan of 192.168.0.201 (all 65535 TCP ports),
banner-grab on open ports, and source-address reachability tests.

Only plain TCP connects are made; services may send their banner first
and it is read - nothing is sent to any service beyond the TCP handshake.
"""
import concurrent.futures as cf
import json
import os
import re
import socket
import subprocess
import time

HOST = "192.168.0.201"
TIMEOUT = 0.6
WORKERS = 350
OUTDIR = os.path.dirname(os.path.abspath(__file__))

RETRYABLE = {23, 24, 35, 55}   # ENFILE, EMFILE, EAGAIN, ENOBUFS
RC_NAMES = {0: "open", 61: "ECONNREFUSED", 111: "ECONNREFUSED",
            60: "ETIMEDOUT", 110: "ETIMEDOUT", 24: "EMFILE", 23: "ENFILE",
            35: "EAGAIN", 51: "ENETUNREACH", 65: "EHOSTUNREACH",
            22: "EINVAL", 49: "EADDRNOTAVAIL", -1: "error"}


def tcp_connect(port, source_ip=None):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(TIMEOUT)
    try:
        if source_ip:
            sock.bind((source_ip, 0))
        return sock.connect_ex((HOST, port))
    except OSError as exc:
        return exc.errno or -1
    finally:
        try:
            sock.close()
        except Exception:
            pass


def scan(ports, workers):
    opened, retry = [], []
    rc_count = {}
    with cf.ThreadPoolExecutor(max_workers=workers) as pool:
        for port, rc in pool.map(lambda p: (p, tcp_connect(p)), ports, chunksize=64):
            rc_count[rc] = rc_count.get(rc, 0) + 1
            if rc == 0:
                opened.append(port)
            elif rc in RETRYABLE:
                retry.append(port)
    return opened, retry, rc_count


def scan_all():
    t0 = time.time()
    ports = list(range(1, 65536))
    opened, retry, rc_count = scan(ports, WORKERS)
    if retry:
        opened2, _, rc2 = scan(retry, 60)
        opened.extend(opened2)
        for k, v in rc2.items():
            rc_count[k] = rc_count.get(k, 0) + v
    return sorted(set(opened)), rc_count, time.time() - t0


def banner(port):
    try:
        sock = socket.create_connection((HOST, port), 3.0)
    except Exception as exc:
        return "<connect failed: %r>" % (exc,)
    try:
        sock.settimeout(2.5)
        try:
            data = sock.recv(512)
        except socket.timeout:
            return "<no banner: timeout>"
        except Exception as exc:
            return "<no banner: %r>" % (exc,)
        if not data:
            return "<no banner: closed>"
        if port == 3306 and len(data) > 6 and data[4] == 10:
            end = data.find(b"\x00", 5)
            if end > 5:
                return "MySQL greeting: server_version=%s" % data[5:end].decode("latin1")
        printable = "".join(chr(b) if 32 <= b < 127 else "." for b in data[:256])
        return printable
    finally:
        try:
            sock.close()
        except Exception:
            pass


def local_ipv4s():
    ips = set()
    for cmd in (["ifconfig"], ["ip", "-4", "addr"]):
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
        except Exception:
            continue
        if out.returncode == 0:
            for m in re.finditer(r"\binet (?:addr:)?(\d+\.\d+\.\d+\.\d+)", out.stdout):
                ip = m.group(1)
                if not ip.startswith("127."):
                    ips.add(ip)
    return sorted(ips)


def source_tests():
    results = []
    for ip in local_ipv4s():
        rc = tcp_connect(3306, source_ip=ip)
        results.append({"source_ip": ip, "tcp_3306_rc": rc,
                        "rc_name": RC_NAMES.get(rc, str(rc)), "connect_ok": rc == 0})
    return results


def main():
    result = {"host": HOST,
              "scan_started_utc": time.strftime("%Y-%m-%d %H:%M:%SZ", time.gmtime())}
    opened, rc_count, secs = scan_all()
    result["open_ports"] = opened
    result["connect_result_counts"] = {RC_NAMES.get(k, str(k)): v for k, v in rc_count.items()}
    result["scan_seconds"] = round(secs, 1)
    result["banners"] = {p: banner(p) for p in opened}
    result["source_tests"] = source_tests()
    text = json.dumps(result, indent=2, ensure_ascii=False)
    print(text)
    with open(os.path.join(OUTDIR, "port_scan_report.json"), "w") as fh:
        fh.write(text)


if __name__ == "__main__":
    main()
