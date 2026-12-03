"""
Phone cameras for the Swing Lab: pairing codes and tokens (standard library only).

The Record page shows a 6-digit code (valid CODE_S, one use). A phone that types it on
https://<mac>.local:8767/phone gets a random token, which it sends as X-Phone-Token on every
call. Tokens are stored hashed (SHA-256) in ~/Library/Application Support/Swing Lab/phones.json,
so a paired phone stays paired across restarts until it is forgotten on the Record page.
Wrong codes: MAX_TRIES per code, then the code is dead; more than LOCK_FAILS wrong codes in
LOCK_S lock pairing until a new code is made.
"""
import hashlib
import json
import os
import secrets
import threading
import time
from pathlib import Path

# per Mac; SWINGLAB_APP_DIR moves it (tests)
APP_DIR = Path(os.environ.get("SWINGLAB_APP_DIR") or Path.home() / "Library" / "Application Support" / "Swing Lab")
CODE_S = 300
MAX_TRIES = 5
LOCK_FAILS, LOCK_S = 20, 600


def _h(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Pairing:
    def __init__(self, store=APP_DIR / "phones.json"):
        self.store = Path(store)
        self.lock = threading.Lock()
        self.code = None            # (code, expires, tries)
        self.fails = []             # times of wrong codes
        self.phones = {}            # token hash -> {id, name, paired, last_seen, camera, fps, ...}
        try:
            self.phones = json.loads(self.store.read_text()).get("phones", {})
        except (OSError, ValueError):
            self.phones = {}

    def _save(self):
        try:
            self.store.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.store.with_suffix(".tmp")
            tmp.write_text(json.dumps({"phones": self.phones}, indent=1))
            tmp.replace(self.store)
        except OSError:
            pass

    def new_code(self):
        with self.lock:
            code = f"{secrets.randbelow(10 ** 6):06d}"
            self.code = [code, time.time() + CODE_S, 0]
            self.fails = []
            return {"code": code, "expires": self.code[1]}

    def code_info(self):
        with self.lock:
            if not self.code or time.time() > self.code[1] or self.code[2] >= MAX_TRIES:
                return None
            return {"code": self.code[0], "expires": self.code[1], "left_s": round(self.code[1] - time.time())}

    def pair(self, code, name):
        now = time.time()
        with self.lock:
            self.fails = [t for t in self.fails if now - t < LOCK_S]
            if len(self.fails) >= LOCK_FAILS:
                return None, "Too many wrong codes: make a new code on the Mac's Record page."
            c = self.code
            if not c or now > c[1]:
                return None, "No pairing code is open: press 'Pair a phone' on the Mac's Record page."
            if c[2] >= MAX_TRIES:
                return None, "That code has had too many tries: make a new one on the Mac."
            if not secrets.compare_digest(str(code or "").strip(), c[0]):
                c[2] += 1
                self.fails.append(now)
                return None, "Wrong code."
            self.code = None                       # one use
            token = secrets.token_urlsafe(32)
            pid = secrets.token_hex(4)
            self.phones[_h(token)] = {"id": pid, "name": (str(name or "Phone").strip() or "Phone")[:40],
                                      "paired": time.strftime("%Y-%m-%d %H:%M"), "last_seen": now}
            self._save()
            return token, None

    def check(self, token):
        """The phone for this token (and marks it seen), or None."""
        if not token:
            return None
        with self.lock:
            p = self.phones.get(_h(token))
            if p:
                p["last_seen"] = time.time()
            return p

    def update(self, token, **info):
        with self.lock:
            p = self.phones.get(_h(token))
            if p:
                p.update({k: v for k, v in info.items() if k in ("camera", "fps", "offset_ms", "rtt_ms", "width", "height")})
                p["last_seen"] = time.time()
                self._save()

    def forget(self, pid):
        with self.lock:
            for k, p in list(self.phones.items()):
                if p["id"] == pid:
                    del self.phones[k]
            self._save()

    def listing(self):
        now = time.time()
        with self.lock:
            return [dict(p, online=now - p.get("last_seen", 0) < 30) for p in self.phones.values()]
