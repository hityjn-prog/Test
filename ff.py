# -*- coding: utf-8 -*-
"""Free Fire: guest login (uid:password) + profile like.

Login logic reused from the user's gen.py / login.py (no account creation here).
"""
import base64
import json
import random
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import requests
from Crypto.Cipher import AES

AES_KEY = b"4>!?DMF*4U+:T$.4"
AES_IV = b"tru1*eN!tIC.b}j~"
CLIENT_SECRET = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"
CONNECT = "https://100067.connect.garena.com"
CLIENT_API = "https://clientbp.ppmainecoonghj.com"
UA_MSDK = "GarenaMSDK/4.0.44(22101316I ;Android 14;en;US;app 1.135.1 2019121503;)"
UA_UNITY = "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)"
LANG_EN = "en"
REGION = "ME"
TIMEOUT = (4, 8)

# --------------------------------------------------------------------------
# device profiles (same list as gen.py)
# --------------------------------------------------------------------------
DEVICES = [
    # (model, brand, android_ver, sdk, build_id, cpu, gpu, gl, w, h, dpi, ram)
    ('vivo V2238', 'vivo', '13', '33', 'TP1A.220624.014', 'ARM64 FP ASIMD AES | 2256 | 8', 'Mali-G610', 'OpenGL ES 3.2 v1.g18p0-01eac0.cd571ae59e7ea544df5464df2f921592', 1280, 720, 340, 5459),
    ('Xiaomi 22101316I', 'Xiaomi', '14', '34', 'UP1A.231005.007', 'ARM64 FP ASIMD AES | 2400 | 8', 'Adreno (TM) 730', 'OpenGL ES 3.2 V@0676.51 (GIT@2a4b2d3)', 1280, 720, 360, 5980),
    ('SM-A546E', 'samsung', '14', '34', 'UP1A.231005.007', 'ARM64 FP ASIMD AES | 2400 | 8', 'Mali-G68', 'OpenGL ES 3.2 v1.r38p1-00eac0', 1280, 720, 240, 6020),
    ('RMX3630', 'realme', '13', '33', 'TP1A.220624.014', 'ARM64 FP ASIMD AES | 2000 | 8', 'Mali-G57 MC3', 'OpenGL ES 3.2 v1.r38p1-00eac0', 1280, 720, 320, 5540),
    ('Redmi Note 12', 'Redmi', '13', '33', 'TQ3A.230805.001', 'ARM64 FP ASIMD AES | 2000 | 8', 'Adreno (TM) 610', 'OpenGL ES 3.2 V@0515.0', 1280, 720, 240, 5980),
    ('OPPO CPH2387', 'OPPO', '13', '33', 'TP1A.220624.014', 'ARM64 FP ASIMD AES | 2000 | 8', 'Mali-G57 MC3', 'OpenGL ES 3.2 v1.r38p1-00eac0', 1280, 720, 240, 5460),
    ('Infinix X6833B', 'Infinix', '13', '33', 'TP1A.220624.014', 'ARM64 FP ASIMD AES | 2000 | 8', 'Mali-G57 MC2', 'OpenGL ES 3.2 v1.r38p1-00eac0', 1280, 720, 360, 5800),
    ('TECNO CK6n', 'TECNO', '13', '33', 'TP1A.220624.014', 'ARM64 FP ASIMD AES | 2000 | 8', 'Mali-G57 MC2', 'OpenGL ES 3.2 v1.r38p1-00eac0', 1280, 720, 240, 5900),
    ('HUAWEI STK-LX1', 'HUAWEI', '12', '31', 'HUAWEISTK-L21', 'ARM64 FP ASIMD AES | 1800 | 8', 'Mali-G51 MP4', 'OpenGL ES 3.2 v1.r20p0-01eac0', 1280, 720, 320, 5400),
    ('moto g84 5G', 'motorola', '13', '33', 'TQ3A.230805.001', 'ARM64 FP ASIMD AES | 2200 | 8', 'Adreno (TM) 619', 'OpenGL ES 3.2 V@0515.0', 1280, 720, 240, 5980),
    ('2201117TG', 'Xiaomi', '13', '33', 'TKQ1.221114.001', 'ARM64 FP ASIMD AES | 2000 | 8', 'Adreno (TM) 610', 'OpenGL ES 3.2 V@0515.0', 1280, 720, 320, 5980),
    ('SM-A145F', 'samsung', '13', '33', 'TP1A.220624.014', 'ARM64 FP ASIMD AES | 2000 | 8', 'Mali-G52', 'OpenGL ES 3.2 v1.r38p1-00eac0', 1280, 720, 320, 5900),
    ('CPH2685', 'OPPO', '14', '34', 'UKQ1.231003.002', 'ARM64 FP ASIMD AES | 2200 | 8', 'Mali-G615 MC2', 'OpenGL ES 3.2 v1.r38p1-00eac0', 1280, 720, 360, 6020),
    ('vivo V2244', 'vivo', '14', '34', 'UP1A.231005.007', 'ARM64 FP ASIMD AES | 2200 | 8', 'Adreno (TM) 642L', 'OpenGL ES 3.2 v1.g18p0-01eac0', 1280, 720, 360, 6000),
    ('Redmi 12C', 'Redmi', '12', '31', 'SP1A.210812.016', 'ARM64 FP ASIMD AES | 2000 | 8', 'Mali-G52 MC2', 'OpenGL ES 3.2 v1.r38p1-00eac0', 1280, 720, 340, 5400),
    ('Infinix X6762', 'Infinix', '13', '33', 'TP1A.220624.014', 'ARM64 FP ASIMD AES | 2200 | 8', 'Mali-G57 MC2', 'OpenGL ES 3.2 v1.r38p1-00eac0', 1280, 720, 360, 5980),
    ('OnePlus CPH2449', 'OnePlus', '14', '34', 'UP1A.231005.007', 'ARM64 FP ASIMD AES | 2800 | 8', 'Adreno (TM) 740', 'OpenGL ES 3.2 V@0676.51', 1280, 720, 340, 12000),
    ('HONOR X9b', 'HONOR', '13', '33', 'TP1A.220624.014', 'ARM64 FP ASIMD AES | 2200 | 8', 'Adreno (TM) 642L', 'OpenGL ES 3.2 V@0515.0', 1280, 720, 320, 8000),
    ('Nokia G42 5G', 'HMD Global', '13', '33', 'TP1A.220624.014', 'ARM64 FP ASIMD AES | 2200 | 8', 'Adreno (TM) 619', 'OpenGL ES 3.2 V@0515.0', 1280, 720, 320, 6000),
    ('ZTE Blade V50', 'ZTE', '13', '33', 'TP1A.220624.014', 'ARM64 FP ASIMD AES | 2000 | 8', 'Mali-G57 MC2', 'OpenGL ES 3.2 v1.r38p1-00eac0', 1280, 720, 320, 6000),
    ('Sony XQ-DC54', 'Sony', '14', '34', 'UP1A.231005.007', 'ARM64 FP ASIMD AES | 2400 | 8', 'Adreno (TM) 710', 'OpenGL ES 3.2 V@0676.51', 1280, 720, 360, 8000),
    ('Lenovo TB-X606F', 'Lenovo', '12', '31', 'SP1A.210812.016', 'ARM64 FP ASIMD AES | 2000 | 8', 'Mali-G52 MC2', 'OpenGL ES 3.2 v1.r38p1-00eac0', 1280, 720, 320, 4000),
    ('Redmi 13C', 'Xiaomi', '13', '33', 'TP1A.220624.014', 'ARM64 FP ASIMD AES | 2000 | 8', 'Mali-G52 MC2', 'OpenGL ES 3.2 v1.r38p1-00eac0', 1280, 720, 320, 6000),
    ('POCO M6 Pro', 'Xiaomi', '14', '34', 'UP1A.231005.007', 'ARM64 FP ASIMD AES | 2200 | 8', 'Mali-G52 MC2', 'OpenGL ES 3.2 v1.r38p1-00eac0', 1280, 720, 320, 8000),
    ('vivo Y36', 'vivo', '13', '33', 'TP1A.220624.014', 'ARM64 FP ASIMD AES | 2200 | 8', 'Adreno (TM) 610', 'OpenGL ES 3.2 V@0515.0', 1280, 720, 320, 8000),
    ('OPPO A78 4G', 'OPPO', '13', '33', 'TP1A.220624.014', 'ARM64 FP ASIMD AES | 2200 | 8', 'Adreno (TM) 610', 'OpenGL ES 3.2 V@0515.0', 1280, 720, 320, 8000),
    ('realme C55', 'realme', '13', '33', 'TP1A.220624.014', 'ARM64 FP ASIMD AES | 2000 | 8', 'Mali-G52', 'OpenGL ES 3.2 v1.r38p1-00eac0', 1280, 720, 320, 6000),
    ('SM-A055F', 'samsung', '13', '33', 'TP1A.220624.014', 'ARM64 FP ASIMD AES | 2000 | 8', 'Mali-G52', 'OpenGL ES 3.2 v1.r38p1-00eac0', 1280, 720, 320, 4000),
]

_tls = threading.local()


def _sess():
    s = getattr(_tls, "s", None)
    if s is None:
        s = requests.Session()
        _tls.s = s
    return s


def pick_device():
    return random.choice(DEVICES)


# --------------------------------------------------------------------------
# protobuf / crypto helpers
# --------------------------------------------------------------------------
def _varint(v):
    out = bytearray()
    while v > 127:
        out.append((v & 0x7F) | 0x80)
        v >>= 7
    out.append(v)
    return bytes(out)


def _field(n, v):
    if isinstance(v, bool):
        v = 1 if v else 0
    if isinstance(v, int):
        return _varint((n << 3) | 0) + _varint(v)
    b = v.encode() if isinstance(v, str) else bytes(v)
    return _varint((n << 3) | 2) + _varint(len(b)) + b


def build_proto(fields):
    return b"".join(_field(n, v) for n, v in fields.items())


def aes_encrypt(raw):
    pad = 16 - len(raw) % 16
    return AES.new(AES_KEY, AES.MODE_CBC, AES_IV).encrypt(raw + bytes([pad]) * pad)


def parse_proto(buf):
    i = 0
    out = {}
    while i < len(buf):
        try:
            r = 0
            s = 0
            while True:
                c = buf[i]
                i += 1
                r |= (c & 0x7F) << s
                s += 7
                if not c & 0x80:
                    break
            f = r >> 3
            wt = r & 7
            if wt == 0:
                v = 0
                s = 0
                while True:
                    c = buf[i]
                    i += 1
                    v |= (c & 0x7F) << s
                    s += 7
                    if not c & 0x80:
                        break
            elif wt == 2:
                l = 0
                s = 0
                while True:
                    c = buf[i]
                    i += 1
                    l |= (c & 0x7F) << s
                    s += 7
                    if not c & 0x80:
                        break
                v = buf[i:i + l]
                i += l
            elif wt == 5:
                v = buf[i:i + 4]
                i += 4
            elif wt == 1:
                v = buf[i:i + 8]
                i += 8
            else:
                break
            out.setdefault(f, []).append(v)
        except Exception:
            break
    return out


# --------------------------------------------------------------------------
# version
# --------------------------------------------------------------------------
_ver_lock = threading.Lock()
_ver_cache = {"t": 0.0, "data": None}


def get_version(session=None):
    with _ver_lock:
        if _ver_cache["data"] and time.time() - _ver_cache["t"] < 1800:
            return _ver_cache["data"]
    session = session or _sess()
    params = {
        "version": "1.135.4", "lang": "en", "device": "android", "channel": "3rd_party",
        "appstore": "thirdparty", "region": "DEFAULT", "release_version": "OB56",
        "whitelist_version": "1.8.1", "whitelist_sp_version": "1.0.0",
        "device_name": "vivo V2238", "device_CPU": "ARM64 FP ASIMD AES",
        "device_GPU": "Mali-G610", "device_mem": "5460",
    }
    headers = {
        "User-Agent": UA_UNITY, "Accept": "*/*", "Accept-Encoding": "deflate, gzip",
        "X-GA-SV": str(int(time.time())), "Content-Type": "application/x-www-form-urlencoded",
        "X-Unity-Version": "2018.4.12f1",
    }
    for url in ("https://version.ggwhitehawk.com/live/ver.php",
                "https://version.common.redflamenco.com/live/ver.php",
                "https://vnversion.ppmainecoonghj.com/live/ver.php"):
        try:
            r = session.get(url, params=params, headers=headers, timeout=TIMEOUT)
            j = r.json()
            if j.get("server_url"):
                d = {
                    "client_version": str(j.get("remote_version") or "1.135.9"),
                    "release_version": str(j.get("latest_release_version") or "OB56"),
                    "client_version_code": str(j.get("client_version_code") or "2019121503"),
                    "server_url": str(j["server_url"]).rstrip("/"),
                }
                with _ver_lock:
                    _ver_cache["data"] = d
                    _ver_cache["t"] = time.time()
                return d
        except Exception:
            continue
    return {
        "client_version": "1.135.9", "release_version": "OB56",
        "client_version_code": "2019121503",
        "server_url": "https://loginbp.ppmainecoonghj.com",
    }


# --------------------------------------------------------------------------
# login flow (same as gen.py)
# --------------------------------------------------------------------------
class RateLimited(RuntimeError):
    pass


def token_grant(session, uid, password_hash):
    body = json.dumps({
        "client_id": 100067, "client_secret": CLIENT_SECRET, "client_type": 2,
        "device_id": "", "password": password_hash, "response_type": "token",
        "uid": int(uid),
    }, separators=(",", ":"))
    r = session.post(
        CONNECT + "/api/v2/oauth/guest/token:grant",
        headers={"User-Agent": UA_MSDK, "Content-Type": "application/json; charset=utf-8",
                 "Accept": "application/json"},
        data=body.encode(), timeout=TIMEOUT,
    )
    if r.status_code == 429:
        raise RateLimited("grant_rate_limited")
    j = r.json()
    if j.get("code") != 0:
        raise RuntimeError("grant:" + str(j.get("error") or j)[:120])
    d = j["data"]
    return d["access_token"], d["open_id"], d.get("uid", uid)


def major_login(session, ver, open_id, access_token, dev, lang, region, ip, auth_jwt=""):
    hdr = {
        "User-Agent": UA_UNITY, "Connection": "Keep-Alive", "Accept-Encoding": "deflate, gzip",
        "X-Unity-Version": "2018.4.12f1", "X-GA": "v1 1",
        "ReleaseVersion": ver["release_version"], "X-GA-SV": str(int(time.time())),
        "Content-Type": "application/x-www-form-urlencoded", "Accept": "*/*",
        "Authorization": ("Bearer " + auth_jwt) if auth_jwt else "Bearer",
    }
    model, brand, av, sdk, build, cpu, gpu, gl, w, h, dpi, ram = dev
    f = {
        3: time.strftime("%Y-%m-%d %H:%M:%S"), 4: "free fire", 5: 1,
        7: ver["client_version"], 8: "Android OS %s / API-%s (%s)" % (av, sdk, build),
        9: "Handheld", 10: random.choice(["45412", "45413", "45404", "45405", "45402"]),
        11: "WIFI", 12: w, 13: h, 14: str(dpi), 15: cpu, 16: ram, 17: gpu, 18: gl,
        19: "%s|%s" % (brand, uuid.uuid4()), 20: ip, 21: lang or LANG_EN, 22: open_id,
        23: "4", 24: "Handheld", 25: model, 26: region, 29: access_token, 30: 1,
        41: "45412", 42: "WIFI", 57: "1ac4b80ecf0478a44203bf8fac6120f5",
        60: 28294, 61: 23330, 62: 2268, 64: 23458, 65: 28294, 66: 23458, 67: 28294,
        70: 4, 73: 1,
        74: "/data/app/~~WdrRGrSpLpM8bAOBWGlNbA==/com.dts.freefireth-6xEWJNa-_NAixi-6sdVZ4Q==/lib/arm64",
        76: 1,
        77: "5c88d87289ac28a96ef28de08b51e00c|/data/app/~~WdrRGrSpLpM8bAOBWGlNbA==/com.dts.freefireth-6xEWJNa-_NAixi-6sdVZ4Q==/base.apk",
        78: 6, 79: 2, 81: "64", 83: ver["client_version_code"], 85: 3, 86: "OpenGLES2",
        87: 8191, 88: 4, 92: 10247, 93: "3rd_party", 94: FIELD_94, 95: 2000000,
        96: '{"cur_rate":[30,45,60],"support_etc2":false}', 97: 1, 98: 1, 99: "4",
        100: "4", 102: FIELD_102, 104: 54817, 105: 1,
        106: "https://dl.cdn.freefiremobile.com/live/ABHotUpdates/|https://dl-core.cdn.freefiremobile.com/live/ABHotUpdates/|6a424c8e961f5b2ca2bb70259b5a2685",
        107: "1.4ef81b4991eb0446", 108: FIELD_108,
    }
    r = session.post(ver["server_url"] + "/MajorLogin", data=aes_encrypt(build_proto(f)),
                     headers=hdr, timeout=TIMEOUT)
    if r.status_code != 200 or not r.content:
        raise RuntimeError("major_login_http:%s" % r.status_code)
    for off in (64, 0, 8, 16, 32, 48, 56, 72, 80, 96, 112, 128):
        if len(r.content) <= off:
            continue
        p = parse_proto(r.content[off:])
        tok = p.get(8, [b""])[0]
        if isinstance(tok, bytes) and tok.startswith(b"eyJ"):
            return {
                "jwt": tok.decode(),
                "account_id": str(p.get(1, [""])[0]),
                "region": p.get(2, [b""])[0].decode() if p.get(2) else region,
            }
    raise RuntimeError("major_login_no_jwt")


FIELD_94 = "KqsHTwiTohVhL9t8dpkxEb+jnDYS4XLx3F617IpTZGMdiHOry35g2vDq4qeKEYV2tvoXWzkaKK46MPd0Zxrs7OgDN9vPvi4c64TQffvaCBIFBMOH"
FIELD_102 = bytes.fromhex("4001164e020d0b5364")
FIELD_108 = bytes.fromhex(
    "47475245010101006b020000966fe669f7b53b3a128690a879e4888138ef11480103b4902e4200ad68fba25ce117cc06f1715112325b0f0c53657c1ad2a7e37e35a95df28b709e091343dbb55e132ce3f387c2d9e5becfe6cbdfc8a4c30450fbca3b80c87b53e999dd3534be12ac811ee8c043a262f2c64c7a461cea083d9415d392eeeddeeeeac4735834db3459d2551f771d4752d8dc1b28cef9b9702b4191ec3619091dfb1b54ac47af3915d7afeaf9f45e33a878e846502f5aaefd2ba5faa44958df675130fa55902901f009cc4dc0fe067ddf88b71c5490ff5d0243c7ffdf3dd224f1902ca718bbd36d32c082e6127ebe9f054cad8a372fdc50d6dd464ba3e441f2628a3a7507428c2a32626699e1ba790958e0720ac708cc9e00b1c52ded33c87cf8909eec19a07c8623b826a575d5e19381f794d7a15c103ffc26be796eadf06734a9adb819a6d9204785fa4fd0dc71750a623e17adcf737aaff94f5622874c617520df8fde6ccc74403a5b75b492bbad087615a1e51ba348")


def login_account(uid, password_hash, region=REGION, tries=3):
    """uid + password hash -> MajorLogin -> {jwt, account_id, region}"""
    session = requests.Session()
    dev = pick_device()
    last = None
    for t in range(max(1, tries)):
        try:
            at, oid, _ = token_grant(session, str(uid), password_hash)
            ver = get_version(session)
            return major_login(session, ver, oid, at, dev, LANG_EN, region, "0.0.0.0")
        except Exception as e:
            last = e
            time.sleep(0.5 + t * 0.5)
    raise last


# --------------------------------------------------------------------------
# profile like
# --------------------------------------------------------------------------
def like_profile(jwt, target_id, region=REGION, release_version="OB56"):
    """POST /LikeProfile -> HTTP status (200 = done)."""
    payload = build_proto({1: int(target_id), 2: region})
    body = base64.b64encode(aes_encrypt(payload))
    hdr = {
        "User-Agent": UA_UNITY, "Accept": "*/*", "Accept-Encoding": "deflate, gzip",
        "X-GA-SV": str(int(time.time())), "Authorization": "Bearer " + jwt,
        "X-GA": "v1 1", "ReleaseVersion": release_version,
        "Content-Type": "application/x-www-form-urlencoded",
        "X-Unity-Version": "2018.4.12f1",
    }
    r = _sess().post(CLIENT_API + "/LikeProfile", data=body, headers=hdr, timeout=TIMEOUT)
    return r.status_code


# --------------------------------------------------------------------------
# account pool + like runner
# --------------------------------------------------------------------------
class AccountPool:
    def __init__(self, path, threads=12, region=REGION):
        self.accounts = []
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if ":" not in line:
                    continue
                uid, pw = line.split(":", 1)
                if uid and pw:
                    self.accounts.append({"uid": uid.strip(), "pw": pw.strip()})
        self.threads = threads
        self.region = region
        self._jwt = {}
        self._lock = threading.Lock()
        self._cursor = 0

    def __len__(self):
        return len(self.accounts)

    def pick(self, count):
        n = max(1, min(int(count), len(self.accounts)))
        with self._lock:
            start = self._cursor % len(self.accounts)
            self._cursor = (start + n) % len(self.accounts)
        accs = self.accounts[start:start + n]
        if len(accs) < n:
            accs = accs + self.accounts[:n - len(accs)]
        return accs

    def jwt_for(self, acc, force=False):
        uid = acc["uid"]
        now = time.time()
        with self._lock:
            got = self._jwt.get(uid)
        if got and not force and now - got["t"] < 4 * 3600:
            return got["jwt"]
        res = login_account(uid, acc["pw"], region=self.region)
        with self._lock:
            self._jwt[uid] = {"jwt": res["jwt"], "t": now}
        return res["jwt"]

    def invalidate(self, uid):
        with self._lock:
            self._jwt.pop(uid, None)


def cleanup(pool=None):
    """Clear in-memory caches (tokens / version / sessions) after each send."""
    try:
        if pool is not None:
            with pool._lock:
                pool._jwt.clear()
    except Exception:
        pass
    try:
        with _ver_lock:
            _ver_cache["data"] = None
            _ver_cache["t"] = 0.0
    except Exception:
        pass
    try:
        s = getattr(_tls, "s", None)
        if s is not None:
            try:
                s.close()
            except Exception:
                pass
            _tls.s = None
    except Exception:
        pass


def send_likes(pool, target_id, count, on_progress=None):
    """Like `target_id` with `count` accounts. Returns (ok, fail, total)."""
    accs = pool.pick(count)
    total = len(accs)
    state = {"done": 0, "ok": 0, "fail": 0}
    lock = threading.Lock()

    def work(acc):
        good = False
        for attempt in range(2):
            try:
                jwt = pool.jwt_for(acc, force=(attempt > 0))
                st = like_profile(jwt, target_id, region=pool.region)
                if st == 200:
                    good = True
                    break
                if st in (401, 403):
                    pool.invalidate(acc["uid"])
                    continue
                break
            except Exception:
                pool.invalidate(acc["uid"])
        with lock:
            state["done"] += 1
            state["ok" if good else "fail"] += 1
            snap = (state["done"], state["ok"], state["fail"])
        if on_progress:
            try:
                on_progress(snap[0], snap[1], snap[2], total)
            except Exception:
                pass
        return good

    with ThreadPoolExecutor(max_workers=max(1, pool.threads)) as ex:
        list(ex.map(work, accs))
    return state["ok"], state["fail"], total
