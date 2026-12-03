"""
HTTPS for the phone camera page: a small local certificate authority and a server
certificate for this Mac on the local network, made with macOS's own /usr/bin/openssl.

iPhone Safari only allows the camera on HTTPS. A plain self-signed server certificate
would have to be re-trusted every time the Mac's address changes, so instead:
  * a CA is made ONCE per Mac (10 years) - the iPhone installs and fully trusts it once
    (Settings > General > VPN & Device Management > install; then General > About >
    Certificate Trust Settings > on);
  * the server certificate (397 days, the most iOS accepts) is signed by that CA for
    <LocalHostName>.local and the Mac's current LAN addresses, and is remade automatically
    whenever those change or it is near expiry.

Everything lives in ~/Library/Application Support/Swing Lab/certs/ (per Mac; not in the repository
or Git). The CA key never leaves that folder; only ca.crt (public) is served to the phone.
Standard library + /usr/bin/openssl.
"""
import datetime as dt
import json
import os
import socket
import ssl
import subprocess
from pathlib import Path

OPENSSL = "/usr/bin/openssl"
# per Mac; SWINGLAB_APP_DIR moves it (tests)
APP_DIR = Path(os.environ.get("SWINGLAB_APP_DIR") or Path.home() / "Library" / "Application Support" / "Swing Lab")
CERT_DIR = APP_DIR / "certs"
SERVER_DAYS = 397
RENEW_DAYS = 30


def local_hostname():
    """Bonjour name (what <name>.local resolves to on the LAN), e.g. My-Mac."""
    try:
        out = subprocess.run(["/usr/sbin/scutil", "--get", "LocalHostName"], capture_output=True, text=True, timeout=5)
        name = out.stdout.strip()
        if name:
            return name
    except (OSError, subprocess.SubprocessError):
        pass
    return socket.gethostname().split(".")[0]


def lan_addresses():
    """IPv4 addresses of the Wi-Fi/Ethernet interfaces that are up (no loopback)."""
    ips = set()
    for ifc in ("en0", "en1", "en2", "en3", "en4", "en5", "en6", "en7", "en8"):
        try:
            out = subprocess.run(["/usr/sbin/ipconfig", "getifaddr", ifc], capture_output=True, text=True, timeout=3)
            ip = out.stdout.strip()
            if ip and not ip.startswith("127."):
                ips.add(ip)
        except (OSError, subprocess.SubprocessError):
            pass
    try:                                         # the address of the default route
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.0.2.1", 9))              # TEST-NET: nothing is sent
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith("127."))


def _run(args, cwd):
    r = subprocess.run([OPENSSL] + args, cwd=cwd, capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise RuntimeError(f"openssl {' '.join(args[:2])} failed: {r.stderr.strip()[-400:]}")


def _not_after(cert):
    r = subprocess.run([OPENSSL, "x509", "-noout", "-enddate", "-in", str(cert)], capture_output=True, text=True)
    txt = r.stdout.strip().split("=", 1)[-1]
    try:
        return dt.datetime.strptime(txt, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def _make_ca(d, host):
    (d / "ca.cnf").write_text(
        "[req]\ndistinguished_name=dn\nx509_extensions=ext\nprompt=no\n"
        f"[dn]\nCN=Swing Lab local CA ({host})\nO=Golf Passion Project\n"
        "[ext]\nbasicConstraints=critical,CA:true,pathlen:0\nkeyUsage=critical,keyCertSign,cRLSign\n"
        "subjectKeyIdentifier=hash\n")
    _run(["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-sha256", "-days", "3650",
          "-keyout", "ca.key", "-out", "ca.crt", "-config", "ca.cnf"], d)
    os.chmod(d / "ca.key", 0o600)


def _make_server(d, host, ips):
    names = [f"{host}.local", "localhost"]
    san = ",".join([f"DNS:{n}" for n in names] + [f"IP:{ip}" for ip in ips + ["127.0.0.1"]])
    (d / "server.cnf").write_text(f"[req]\ndistinguished_name=dn\nprompt=no\n[dn]\nCN={host}.local\nO=Swing Lab\n")
    (d / "server_ext.cnf").write_text(
        "basicConstraints=CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\n"
        f"extendedKeyUsage=serverAuth\nsubjectAltName={san}\nauthorityKeyIdentifier=keyid\n")
    _run(["req", "-new", "-newkey", "rsa:2048", "-nodes", "-sha256", "-keyout", "server.key",
          "-out", "server.csr", "-config", "server.cnf"], d)
    _run(["x509", "-req", "-sha256", "-in", "server.csr", "-CA", "ca.crt", "-CAkey", "ca.key",
          "-CAcreateserial", "-days", str(SERVER_DAYS), "-out", "server.crt", "-extfile", "server_ext.cnf"], d)
    os.chmod(d / "server.key", 0o600)
    (d / "server.json").write_text(json.dumps({"host": host, "ips": ips}, indent=1))


def ensure(cert_dir=CERT_DIR):
    """Makes the CA (once) and a current server certificate. Returns a dict with the paths,
    the host name, the addresses and whether anything was (re)made."""
    d = Path(cert_dir)
    d.mkdir(parents=True, exist_ok=True)
    os.chmod(d, 0o700)
    host, ips = local_hostname(), lan_addresses()
    made = []
    if not (d / "ca.crt").exists() or not (d / "ca.key").exists():
        _make_ca(d, host)
        for f in ("server.crt", "server.key", "server.json"):
            (d / f).unlink(missing_ok=True)
        made.append("ca")
    try:
        cur = json.loads((d / "server.json").read_text())
    except (OSError, ValueError):
        cur = None
    end = _not_after(d / "server.crt") if (d / "server.crt").exists() else None
    stale = (end is None or end - dt.datetime.now(dt.timezone.utc) < dt.timedelta(days=RENEW_DAYS))
    if cur != {"host": host, "ips": ips} or stale or not (d / "server.key").exists():
        _make_server(d, host, ips)
        made.append("server")
    return {"dir": str(d), "ca": str(d / "ca.crt"), "cert": str(d / "server.crt"), "key": str(d / "server.key"),
            "host": host, "local_name": f"{host}.local", "ips": ips, "made": made}


def ssl_context(info):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(info["cert"], info["key"])
    return ctx
