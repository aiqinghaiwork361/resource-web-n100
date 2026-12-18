#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Read-only MySQL exposure probe for 192.168.0.201:3306

What it does (nothing else):
  1. Reads the server greeting packet: version, capability flags, auth plugin.
  2. Sends exactly ONE handshake response using a fabricated, non-existent
     username and an EMPTY password, purely to observe the server's
     enforcement response. This cannot log in (the account does not exist);
     no real account name and no password is ever tried.
  3. Attempts a TLS handshake (SSLRequest) to record TLS support + certificate.

No SQL queries are executed. No data is read or written on the server.
"""
import json
import os
import socket
import ssl
import struct
import time

HOST = "192.168.0.201"
PORT = 3306
TIMEOUT = 6.0
OUTDIR = os.path.dirname(os.path.abspath(__file__))

CAP_NAMES = {
    0x00000001: "CLIENT_LONG_PASSWORD",
    0x00000002: "CLIENT_FOUND_ROWS",
    0x00000004: "CLIENT_LONG_FLAG",
    0x00000008: "CLIENT_CONNECT_WITH_DB",
    0x00000020: "CLIENT_COMPRESS",
    0x00000040: "CLIENT_ODBC",
    0x00000080: "CLIENT_LOCAL_FILES",
    0x00000100: "CLIENT_IGNORE_SPACE",
    0x00000200: "CLIENT_PROTOCOL_41",
    0x00000400: "CLIENT_INTERACTIVE",
    0x00000800: "CLIENT_SSL",
    0x00001000: "CLIENT_IGNORE_SIGPIPE",
    0x00002000: "CLIENT_TRANSACTIONS",
    0x00008000: "CLIENT_SECURE_CONNECTION",
    0x00010000: "CLIENT_MULTI_STATEMENTS",
    0x00020000: "CLIENT_MULTI_RESULTS",
    0x00040000: "CLIENT_PS_MULTI_RESULTS",
    0x00080000: "CLIENT_PLUGIN_AUTH",
    0x00100000: "CLIENT_CONNECT_ATTRS",
    0x00200000: "CLIENT_PLUGIN_AUTH_LENENC_CLIENT_DATA",
    0x00400000: "CLIENT_CAN_HANDLE_EXPIRED_PASSWORDS",
    0x00800000: "CLIENT_SESSION_TRACK",
    0x01000000: "CLIENT_DEPRECATE_EOF",
    0x02000000: "CLIENT_OPTIONAL_RESULTSET_METADATA",
    0x04000000: "CLIENT_ZSTD_COMPRESSION_ALGORITHM",
    0x08000000: "CLIENT_QUERY_ATTRIBUTES",
    0x10000000: "CLIENT_MULTI_FACTOR_AUTHENTICATION",
    0x20000000: "CLIENT_CAPABILITY_EXTENSION",
    0x40000000: "CLIENT_SSL_VERIFY_SERVER_CERT",
    0x80000000: "CLIENT_REMEMBER_OPTIONS",
}


def recvn(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("connection closed by peer")
        buf += chunk
    return buf


def read_packet(sock):
    hdr = recvn(sock, 4)
    length = hdr[0] | (hdr[1] << 8) | (hdr[2] << 16)
    seq = hdr[3]
    payload = recvn(sock, length) if length else b""
    return seq, payload


def write_packet(sock, payload, seq):
    length = len(payload)
    header = bytes((length & 0xFF, (length >> 8) & 0xFF, (length >> 16) & 0xFF, seq & 0xFF))
    sock.sendall(header + payload)


def parse_greeting(payload):
    pos = 0
    proto = payload[pos]
    pos += 1
    end = payload.index(b"\x00", pos)
    version = payload[pos:end].decode("latin1")
    pos = end + 1
    conn_id = struct.unpack_from("<I", payload, pos)[0]
    pos += 4
    salt1 = payload[pos:pos + 8]
    pos += 8
    pos += 1  # filler
    cap_lo = struct.unpack_from("<H", payload, pos)[0]
    pos += 2
    charset = payload[pos]
    pos += 1
    status = struct.unpack_from("<H", payload, pos)[0]
    pos += 2
    cap_hi = struct.unpack_from("<H", payload, pos)[0]
    pos += 2
    caps = cap_lo | (cap_hi << 16)
    auth_len = payload[pos]
    pos += 1
    pos += 10  # reserved
    salt2 = b""
    plugin = ""
    if caps & 0x00080000:  # CLIENT_PLUGIN_AUTH
        if caps & 0x00008000:  # CLIENT_SECURE_CONNECTION
            n2 = max(13, auth_len - 8)
            salt2 = payload[pos:pos + n2]
            pos += n2
        end2 = payload.find(b"\x00", pos)
        if end2 == -1:
            end2 = len(payload)
        plugin = payload[pos:end2].decode("latin1", "replace")
    return {
        "protocol_version": proto,
        "server_version": version,
        "connection_id": conn_id,
        "capabilities_hex": "0x%08x" % caps,
        "capabilities_set": [name for bit, name in CAP_NAMES.items() if caps & bit],
        "server_charset_id": charset,
        "status_flags": status,
        "auth_plugin_name": plugin,
        "auth_plugin_data_len_field": auth_len,
        "salt_bytes": len(salt1) + len(salt2.rstrip(b"\x00")),
        "greeting_len": len(payload),
    }


def base_client_caps(extra=0):
    return 0x00000001 | 0x00000200 | 0x00002000 | 0x00008000 | 0x00080000 | extra
    # LONG_PASSWORD | PROTOCOL_41 | TRANSACTIONS | SECURE_CONNECTION | PLUGIN_AUTH


def probe_auth():
    sock = socket.create_connection((HOST, PORT), TIMEOUT)
    sock.settimeout(TIMEOUT)
    seq, greeting = read_packet(sock)
    info = parse_greeting(greeting)
    fake_user = b"exposure_probe_zz9"  # fabricated; not a real account
    caps = base_client_caps()
    resp = struct.pack("<I", caps) + struct.pack("<I", 16777216) + bytes((33,)) + b"\x00" * 23
    resp += fake_user + b"\x00"        # username
    resp += b"\x00"                    # auth response: zero length = no password
    resp += info["auth_plugin_name"].encode("latin1") + b"\x00"
    write_packet(sock, resp, seq + 1)
    packets = []
    for _ in range(4):
        try:
            rseq, rp = read_packet(sock)
        except Exception as exc:
            packets.append({"type": "READ_END", "detail": repr(exc)})
            break
        if not rp:
            packets.append({"type": "EMPTY"})
            break
        tag = rp[0]
        if tag == 0xFF:
            code = struct.unpack_from("<H", rp, 1)[0]
            msg = rp[9:].decode("latin1", "replace") if len(rp) > 9 else rp[3:].decode("latin1", "replace")
            packets.append({"seq": rseq, "type": "ERR", "error_code": code, "message": msg})
            break
        if tag == 0x00:
            packets.append({"seq": rseq, "type": "OK",
                            "note": "server accepted fabricated credentials - investigate immediately"})
            break
        if tag == 0xFE:
            packets.append({"seq": rseq, "type": "AUTH_SWITCH_REQUEST", "raw_hex": rp[:64].hex()})
            break
        if tag == 0x01:
            packets.append({"seq": rseq, "type": "AUTH_MORE_DATA", "raw_hex": rp[:64].hex(),
                            "note": "server demands full password authentication; stopping (no credentials supplied)"})
            break
        packets.append({"seq": rseq, "type": "UNKNOWN_0x%02x" % tag, "raw_hex": rp[:96].hex()})
        break
    try:
        sock.close()
    except Exception:
        pass
    return info, packets


def probe_tls():
    try:
        sock = socket.create_connection((HOST, PORT), TIMEOUT)
        sock.settimeout(TIMEOUT)
        seq, _ = read_packet(sock)
        req = struct.pack("<I", base_client_caps(0x00000800)) + struct.pack("<I", 16777216) + bytes((33,)) + b"\x00" * 23
        write_packet(sock, req, seq + 1)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        tls = ctx.wrap_socket(sock, server_hostname=HOST)
        der = tls.getpeercert(binary_form=True)
        out = {"tls_established": True, "tls_version": tls.version(),
               "cipher": tls.cipher()[0] if tls.cipher() else None,
               "cert_der_bytes": len(der) if der else 0}
        if der:
            path = os.path.join(OUTDIR, "target_cert.der")
            with open(path, "wb") as fh:
                fh.write(der)
            out["cert_saved"] = path
        tls.close()
        return out
    except Exception as exc:
        return {"tls_established": False, "error": repr(exc)}


def main():
    report = {"target": "%s:%d" % (HOST, PORT),
              "probe_time_utc": time.strftime("%Y-%m-%d %H:%M:%SZ", time.gmtime())}
    try:
        report["reverse_dns"] = list(socket.gethostbyaddr(HOST))
    except Exception as exc:
        report["reverse_dns"] = repr(exc)
    try:
        info, packets = probe_auth()
        report["greeting"] = info
        report["auth_probe"] = {
            "note": "ONE probe: fabricated username 'exposure_probe_zz9' + empty password; cannot log in; no real credentials tried",
            "packets": packets,
        }
    except Exception as exc:
        report["connect_error"] = repr(exc)
    report["tls"] = probe_tls()
    text = json.dumps(report, indent=2, ensure_ascii=False)
    print(text)
    with open(os.path.join(OUTDIR, "mysql_probe_report.json"), "w") as fh:
        fh.write(text)


if __name__ == "__main__":
    main()
