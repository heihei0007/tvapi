#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
我的补充源抓取器（独立于上游同步，不被上游覆盖）

读取仓库根目录 custom_sources.txt：
  - 固定源：名称, 接口网址
  - 订阅源：订阅, GitHub仓库网址 或 txt/md列表网址
  - 排除项：排除, 关键词或网址片段

特点：
  1. 直接复用 python/api下载器.py 的 process() 和 update_list_txt()：
     继承解密、伪装图解包、UA 切换、超时熔断、相对路径补全等能力。
  2. 严格校验：只有返回合法 JSON 且含非空 sites 或 lives 的才写进 list.txt；
     若是多仓列表（JSON 数组或每行一个链接的文本），自动展开提取里面的单仓子接口。
  3. 永不删除已有备份：抓取失败保留旧文件和旧 list.txt 条目（与原生脚本一致）。
  4. 自动发现的源记录在 custom_auto_state.json，验证通过的以后每天自动刷新；
     未测完的候选进入待测队列，后续每天按预算补测，不会一次性拖垮任务。
"""

import base64
import hashlib
import http.cookiejar
import importlib
import json
import os
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote, urlsplit, urlunsplit

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)

CUSTOM_LIST_FILE = "custom_sources.txt"
STATE_FILE = "custom_auto_state.json"
WORKERS = int(os.getenv("CUSTOM_WORKERS") or "8")
TOTAL_BUDGET = int(os.getenv("CUSTOM_BUDGET") or "1800")  # 25 分钟整轮预算
MAX_NEW_PER_RUN = int(os.getenv("MAX_NEW_PER_RUN") or "35")  # 每天最多新测多少个候选
MAX_AUTO_TOTAL = int(os.getenv("MAX_AUTO_TOTAL") or "80")  # 自动订阅累计收录上限
MAX_SUB_CANDIDATES = 120  # 单个订阅源单次最多发现多少个候选进队列
CT_DAILY_REFINE = int(os.getenv("CT_DAILY_REFINE") or "80")  # 城通预筛存活候选每天精测上限
CT_MAX_AUTO_TOTAL = int(os.getenv("CT_MAX_AUTO_TOTAL") or "200")  # 城通自动源累计收录上限（与通用自动源分开算）
CT_PRESCREEN_WORKERS = int(os.getenv("CT_PRESCREEN_WORKERS") or "12")  # 快速预筛并发（只读2KB）
CT_PRESCREEN_BUDGET = int(os.getenv("CT_PRESCREEN_BUDGET") or "600")  # 单次城通预筛最多秒数

_API_DL = None


def api_dl():
    global _API_DL
    if _API_DL is None:
        sys.path.insert(0, os.path.join(ROOT, "python"))
        _API_DL = importlib.import_module("api下载器")
    return _API_DL


# ---------------- URL 工具 ----------------

def to_ascii_url(u):
    """把含中文域名/中文路径/空格的 URL 转成可安全请求的 URI，保留已有 %XX 编码。"""
    u = u.strip()
    sp = urlsplit(u)
    host = sp.hostname or ""
    try:
        host_ascii = host.encode("idna").decode("ascii")
    except Exception:
        host_ascii = host
    netloc = host_ascii
    if sp.port:
        netloc += f":{sp.port}"
    if sp.username:
        netloc = f"{sp.username}:{sp.password or ''}@{netloc}"
    path = quote(sp.path or "", safe="/%:@!$&'()*+,;=-._~")
    query = quote(sp.query or "", safe="=&%?+/:@!$'()*,-._~")
    return urlunsplit((sp.scheme, netloc, path, query, ""))


def canon(u):
    """规范化用于去重：去代理前缀、去 refs/heads、github blob 转 raw、去末尾斜杠。"""
    u = (u or "").strip().rstrip("】)]}，,。;；\"'【")
    m = re.match(r"https?://github\.com/([^/]+)/([^/]+)/(?:blob|raw)/([^/]+)/(.+)$", u)
    if m:
        u = f"https://raw.githubusercontent.com/{m.group(1)}/{m.group(2)}/{m.group(3)}/{m.group(4)}"
    ms = list(re.finditer(r"https?://", u))
    if len(ms) >= 2:
        u = u[ms[-1].start():]
    u = u.replace("/refs/heads/", "/")
    return u.rstrip("/")


def derive_name_from_url(url):
    try:
        sp = urlsplit(url)
        host = sp.hostname or ""
        if host.startswith("xn--"):
            host = host.encode("ascii").decode("idna")
        stem = os.path.basename(sp.path.rstrip("/"))
        if stem.lower() in ("index.json", "api.json", "config.json", "tvbox.json", "m.json", ""):
            stem = host.split(":")[0].split(".")[0] or host
        stem = re.sub(r"\.(json|txt|js)$", "", stem, flags=re.I)
        return (host.split(":")[0][:14] + "_" + stem)[:26] if stem != host.split(":")[0][:14] else stem[:24]
    except Exception:
        return "补充源"


def clean_name(s):
    s = re.sub(r"[\r\n\t|]+", " ", (s or "")).strip()
    s = s.strip("。,，:：-_ ")
    return s[:28] if s else "补充源"


SKIP_EXT = (
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico", ".bmp",
    ".apk", ".ipa", ".dmg", ".exe", ".zip", ".rar", ".7z", ".tar", ".gz",
    ".mp4", ".mp3", ".flv", ".ts", ".m3u", ".m3u8", ".jar", ".css",
    ".woff", ".ttf", ".md5", ".py", ".pyc", ".ipa",
)
SKIP_HOST_KEYWORDS = (
    "shields.io", "img.shields", "github.com", "wmsio.cn",
    "wudaozhe.net", "de5.net", "qzz.io", "wdzb.eu.cc",
    "127.0.0.1", "localhost", "192.168.", "example.com",
    "mpimg.cn", "t.me", "telegram", "qq.com",
    "ctfile.com", "ctfile.co", "pan.quark.cn", "pan.baidu.com", "pan.xunlei.com",
    "123pan.com", "faisco.cn",
)


def url_looks_candidate(u):
    low = u.lower().split("?")[0]
    if any(low.endswith(e) for e in SKIP_EXT):
        return False
    # github.com 非 blob/raw 网页链接不抓（blob 已在 canon 中转 raw）
    if "github.com/" in u.lower() and "github.com" not in u.lower().split("://", 1)[-1].split("/", 1)[0]:
        return False
    if any(k in u.lower() for k in SKIP_HOST_KEYWORDS):
        # github.com 已在 canon 处理掉 blob/raw，剩下的是普通仓库网页
        return False
    return True


def extract_urls_from_text(text):
    if not text:
        return []
    raw = re.findall(r"https?://[^\s<>\"'）)\]】`]+", text)
    out = []
    seen = set()
    for u in raw:
        u = canon(u)
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


# ---------------- 配置与状态 ----------------

def parse_sources_file(path=CUSTOM_LIST_FILE):
    fixed = []       # [(name, url)]
    subs = []        # [url]
    excludes = []    # [keyword]
    if not os.path.exists(path):
        return fixed, subs, excludes
    with open(path, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            um = re.search(r"https?://\S+", line)
            url = um.group(0).rstrip("】)]}，,。") if um else ""
            if line.startswith("排除"):
                kw = re.split(r"[,，:：]", line, maxsplit=1)
                val = kw[1].strip() if len(kw) > 1 else line.replace("排除", "", 1).strip()
                if val:
                    excludes.append(val)
                continue
            if line.startswith("订阅"):
                if url:
                    subs.append(url)
                continue
            if not url:
                continue
            if um:
                before = line[:um.start()].strip().rstrip(",，:：")
                name = clean_name(before) if before else derive_name_from_url(url)
            else:
                name = derive_name_from_url(url)
            fixed.append((name, url))
    return fixed, subs, excludes


def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                s = json.load(f)
            s.setdefault("names", {})
            s.setdefault("auto", {})
            s.setdefault("pending", {})
            s.setdefault("bad", {})
            s.setdefault("ctfile", {"subs": {}})
            return s
        except Exception as e:
            print(f"⚠ 状态文件读取失败，重建：{e}")
    return {"names": {}, "auto": {}, "pending": {}, "bad": {}, "ctfile": {"subs": {}}}


def save_state(state):
    state["stats"] = {"last_run": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(time.time() + 8 * 3600))}
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def load_upstream_info():
    """返回 (上游所有抓取URL集合 canon, 上游/现有list占用的文件名集合)"""
    up_urls = set()
    reserved_files = set()
    if os.path.exists("api_list.json"):
        try:
            al = json.load(open("api_list.json", encoding="utf-8"))
            for it in al.get("API_LIST", []):
                if isinstance(it, (list, tuple)) and len(it) >= 2 and isinstance(it[1], str):
                    up_urls.add(canon(it[1]))
                    reserved_files.add(re.sub(r"[^\w\u4e00-\u9fff]", "_", str(it[0])) + ".json")
            for k, urls in (al.get("API_MIRRORS") or {}).items():
                if not isinstance(urls, list):
                    urls = [urls]
                for u in urls:
                    up_urls.add(canon(str(u)))
                    reserved_files.add(re.sub(r"[^\w\u4e00-\u9fff]", "_", str(k)) + ".json")
        except Exception as e:
            print(f"⚠ api_list.json 读取异常：{e}")
    old_list = api_dl().load_list_txt("list.txt")
    for fn, rec in old_list.items():
        if len(rec) >= 3 and rec[2]:
            up_urls.add(canon(rec[2]))
        reserved_files.add(fn)
    return up_urls, reserved_files, old_list


def allocate_name(url, hint, state, reserved_files):
    """保证 name 对应的 tvbox/<safe>.json 不覆盖非本源的已有文件，且名字稳定复用。"""
    ad = api_dl()
    if url in state["names"]:
        return state["names"][url]
    used_names = {u_name for u_name in state["names"].values()}
    base = clean_name(hint or derive_name_from_url(url))
    cand = base
    n = 1
    while True:
        fn = ad._file_key(cand) + ".json"
        if (cand not in used_names) and (fn not in reserved_files):
            break
        n += 1
        cand = f"{base}-补{n}" if n > 1 else f"{base}-补"
    state["names"][url] = cand
    return cand


# ---------------- 订阅发现 ----------------

def gh_api_get(api_url, token):
    import urllib.request
    headers = {"User-Agent": "custom-sources-bot", "Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(api_url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        if token:
            print(f"  ⚠ GitHub API 带 token 请求失败，改匿名重试：{e}")
            headers.pop("Authorization", None)
            req = urllib.request.Request(api_url, headers=headers)
            with urllib.request.urlopen(req, timeout=20) as resp:
                return json.loads(resp.read().decode("utf-8"))
        raise


def fetch_text(url, timeout_budget=20):
    data = api_dl().http_fetch(to_ascii_url(url), headers={"User-Agent": "Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 okhttp/3.12.13"}, budget=timeout_budget, verify=False, breaker=False)
    for enc in ("utf-8", "gb18030"):
        try:
            return data.decode(enc)
        except Exception:
            continue
    return data.decode("utf-8", errors="ignore")


def is_single_interface_text(text):
    ad = api_dl()
    try:
        obj = json.loads(ad.extract_json(text))
        if isinstance(obj, dict) and ((isinstance(obj.get("sites"), list) and obj["sites"]) or (isinstance(obj.get("lives"), list) and obj["lives"])):
            return True
    except Exception:
        pass
    return False


def discover_from_github_repo(repo_url, known_canon, excludes):
    m = re.search(r"github\.com/([^/\s]+)/([^/\s#?]+)", repo_url)
    if not m:
        print(f"  ⚠ 无法解析 GitHub 仓库地址：{repo_url}")
        return []
    owner, repo = m.group(1), re.sub(r"\.git$", "", m.group(2))
    branch = None
    subdir = ""
    tm = re.search(r"/tree/([^/]+)(?:/(.+))?$", repo_url)
    if tm:
        branch = tm.group(1)
        subdir = (tm.group(2) or "").strip("/")
    token = os.getenv("GITHUB_TOKEN", "").strip()
    info = gh_api_get(f"https://api.github.com/repos/{owner}/{repo}", token)
    if not branch:
        branch = info.get("default_branch", "main")
    tree = gh_api_get(f"https://api.github.com/repos/{owner}/{repo}/git/trees/{branch}?recursive=1", token)
    blobs = [x for x in tree.get("tree", []) if x.get("type") == "blob"]
    print(f"  📦 {owner}/{repo}@{branch}: 共 {len(blobs)} 个文件")

    candidates = []

    def ok_cand(u):
        cu = canon(u)
        if cu in known_canon:
            return False
        if not url_looks_candidate(cu):
            return False
        if any(k and k.lower() in cu.lower() for k in excludes):
            return False
        return True

    # 1) README / 根目录 md 文件里的接口链接（仓库作者最常把接口挂 README）
    md_files = [x["path"] for x in blobs if "/" not in x["path"] and x["path"].lower().endswith(".md")]
    md_files.sort(key=lambda p: (0 if p.lower().startswith("readme") else 1, p))
    for mp in md_files[:3]:
        raw_u = f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{quote(mp)}"
        try:
            txt = fetch_text(raw_u, timeout_budget=15)
            for u in extract_urls_from_text(txt):
                if ok_cand(u):
                    candidates.append(u)
        except Exception as e:
            print(f"    README 读取跳过 ({mp}): {e}")

    # 2) 仓库内疑似接口 JSON 文件（浅层优先，排除配置/词典/过滤目录）
    bad_path_kw = (".github/", "node_modules/", "filter", "tmdb", "dict", "package.json", "tsconfig")
    js_files = []
    for x in blobs:
        p = x["path"]
        if subdir and not p.startswith(subdir + "/"):
            continue
        lp = p.lower()
        if not lp.endswith(".json") or any(k in lp for k in bad_path_kw):
            continue
        depth = p.count("/")
        score = (0 if any(w in lp for w in ("tvbox", "box", "api", "index", "json/")) else 1, depth, p)
        js_files.append((score, p))
    js_files.sort()
    for _, p in js_files[:50]:
        u = f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{quote(p)}"
        if ok_cand(u):
            candidates.append(u)

    # 去重并限量
    out, seen = [], set()
    for u in candidates:
        cu = canon(u)
        if cu not in seen:
            seen.add(cu)
            out.append(u)
        if len(out) >= MAX_SUB_CANDIDATES:
            break
    print(f"  → 从 {owner}/{repo} 提取候选 {len(out)} 个（已排除已知重复/无效链接）")
    return out


def discover_from_url(sub_url, known_canon, excludes):
    txt = fetch_text(sub_url, timeout_budget=20)
    # 若订阅地址本身就是单个合法接口 JSON，不当成列表去拆里面的站点
    if is_single_interface_text(txt):
        cands = [canon(sub_url)]
    else:
        cands = extract_urls_from_text(txt)

    out = []
    for u in cands:
        if canon(u) in known_canon:
            continue
        if not url_looks_candidate(u):
            continue
        if any(k and k.lower() in u.lower() for k in excludes):
            continue
        out.append(u)
        if len(out) >= MAX_SUB_CANDIDATES:
            break
    print(f"  🔗 订阅 {sub_url[:70]}: 提取候选 {len(out)} 个")
    return out


def expand_multi_store_file(fp):
    """
    若刚下载的文件其实是“多仓列表”（JSON 数组含 url 项，或多行文本含多个接口链接），
    返回 [(子名称, 子URL), ...]；否则返回 []。
    """
    try:
        raw = open(fp, "r", encoding="utf-8").read()
    except Exception:
        return []
    # 1) 尝试按 JSON 多仓结构解析
    ad = api_dl()
    try:
        obj = json.loads(ad.extract_json(raw))
        if isinstance(obj, dict):
            # 有些多仓 JSON 用 stores/sites 里放 url 列表
            for key in ("urls", "stores", "repos", "list", "data"):
                if isinstance(obj.get(key), list) and obj[key] and isinstance(obj[key][0], dict) and "url" in obj[key][0]:
                    obj = obj[key]
                    break
        if isinstance(obj, list) and obj:
            items = []
            for it in obj:
                if isinstance(it, dict) and isinstance(it.get("url"), str) and it["url"].startswith("http"):
                    nm = clean_name(str(it.get("name") or derive_name_from_url(it["url"])))
                    items.append((nm, canon(it["url"])))
            return items[:25]
    except Exception:
        pass

    # 2) 文本多行链接（要求至少 2 行各含不同 URL，避免把普通接口里的单个 spider 链接误判）
    if raw.lstrip().startswith("{"):
        return []
    lines = [l.strip() for l in raw.splitlines() if l.strip() and not l.strip().startswith("#")]
    url_lines = []
    for l in lines:
        m = re.search(r"https?://\S+", l)
        if m and url_looks_candidate(m.group(0)):
            u = canon(m.group(0))
            nm = clean_name(l[:m.start()].rstrip(",，:：| ") or derive_name_from_url(u))
            url_lines.append((nm, u))
    if len(url_lines) >= 2:
        uniq, seen = [], set()
        for nm, u in url_lines:
            if u not in seen:
                seen.add(u)
                uniq.append((nm, u))
        return uniq[:25] if len(uniq) >= 2 else []
    return []


# ---------------- 城通网盘订阅与预筛（纯标准库） ----------------

CT_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
CT_API_BASES = ("https://api.ctfile.com", "https://api2.ctfile.com")


def _ssl_ctx():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _ct_opener(referer_host):
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=_ssl_ctx()), urllib.request.HTTPCookieProcessor(cj))
    opener.addheaders = [
        ("User-Agent", CT_UA),
        ("Accept", "application/json, text/plain, */*"),
        ("Origin", f"https://{referer_host}"),
        ("Referer", f"https://{referer_host}/"),
    ]
    return opener


def _json_req(opener, url, data=None, timeout=25):
    headers = {"Accept": "application/json, text/plain, */*"}
    body = None
    if data is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(data).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method="POST" if data is not None else "GET")
    with opener.open(req, timeout=timeout) as r:
        return r.status, json.loads(r.read().decode("utf-8", errors="replace"))


def solve_ct_altcha(opener):
    last_err = None
    for api_base in CT_API_BASES:
        try:
            st, ch = _json_req(opener, f"{api_base}/url/captcha/altcha?captcha_action=share_passcode", timeout=20)
            p = ch["parameters"]
            algo = str(p.get("algorithm", "PBKDF2/SHA-256")).upper()
            if algo != "PBKDF2/SHA-256":
                raise RuntimeError(f"未支持的 ALTCHA 算法: {algo}")
            nonce_b = bytes.fromhex(p["nonce"])
            salt_b = bytes.fromhex(p["salt"])
            cost = int(p.get("cost", 1200))
            kl = int(p.get("keyLength", 32))
            kp_hex = p["keyPrefix"].lower()
            t0 = time.time()
            found = None
            for c in range(5000000):
                dk = hashlib.pbkdf2_hmac("sha256", nonce_b + c.to_bytes(4, "big"), salt_b, cost, kl)
                if dk.hex().startswith(kp_hex):
                    found = (c, dk.hex())
                    break
                if c % 20000 == 0 and time.time() - t0 > 100:
                    raise RuntimeError("ALTCHA 计算超时")
            if not found:
                raise RuntimeError("ALTCHA 5M 内未找到解")
            took = max(1, int((time.time() - t0) * 1000))
            payload = {"challenge": {"parameters": p, "signature": ch["signature"]},
                       "solution": {"counter": found[0], "derivedKey": found[1], "time": took}}
            token = base64.b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode()
            print(f"     ALTCHA 解出 counter={found[0]}，计算用时 {took}ms")
            return api_base, token
        except Exception as e:
            last_err = e
            print(f"  ⚠ 城通验证挑战/求解异常 ({api_base}): {e}")
    raise RuntimeError(f"城通 ALTCHA 验证失败: {last_err}")


def get_ct_access_pass(opener, kind, link_id, passcode):
    api_base, token = solve_ct_altcha(opener)
    q = {"kind": kind, "id": link_id, "folder_id": "0", "fk": "", "passcode": passcode,
         "type_id": "0", "lang_id": "zh-hans", "altcha_token": token}
    st, body = _json_req(opener, f"{api_base}/url/resource?" + urllib.parse.urlencode(q), timeout=25)
    if st != 200 or body.get("code") != 200:
        raise RuntimeError(f"城通 /resource 未通过: HTTP {st} {body.get('msg') or body.get('error_type')}")
    ap = (body.get("data") or {}).get("access_pass")
    if not ap:
        raise RuntimeError("城通 /resource 未返回 access_pass")
    return api_base, ap


def list_ct_dir(opener, api_base, dir_id, passcode, access_pass):
    rows, start = [], 0
    while start < 2000:
        q = {"kind": "dir", "id": dir_id, "folder_id": "0", "fk": "", "passcode": passcode,
             "type_id": "0", "access_pass": access_pass, "lang_id": "zh-hans",
             "start": str(start), "length": "50", "search": ""}
        st, body = _json_req(opener, f"{api_base}/url/listing?" + urllib.parse.urlencode(q), timeout=25)
        if st != 200 or body.get("code") != 200:
            raise RuntimeError(f"城通列目录失败: HTTP {st} {body.get('msg')}")
        data = body.get("data") or {}
        batch = data.get("rows") or []
        rows.extend(batch)
        if not data.get("hasMore") or not batch:
            break
        start += len(batch)
    return rows


def download_ct_txt(opener, api_base, dir_id, passcode, access_pass, row):
    ctx = {"kind": "dir", "id": dir_id, "folder_id": "0", "fk": "", "passcode": passcode,
           "type_id": "0", "access_pass": access_pass, "lang_id": "zh-hans"}
    body = {"context": ctx, "app": False, "verifycode": row.get("verifycode") or "",
            "original_file": row.get("original_file") or {}, "carrier": 0}
    st, res = _json_req(opener, f"{api_base}/url/download", data=body, timeout=30)
    d = res.get("data") if isinstance(res.get("data"), dict) else res
    downurl = (d or {}).get("downurl") or res.get("downurl")
    if st != 200 or not downurl:
        raise RuntimeError(f"城通取下载地址失败: HTTP {st} {res.get('msg')}")
    req = urllib.request.Request(downurl, headers={"User-Agent": CT_UA, "Referer": "https://url55.ctfile.com/"})
    with opener.open(req, timeout=60) as dr:
        raw = dr.read(20 * 1024 * 1024)
    for enc in ("utf-8-sig", "gb18030", "utf-8"):
        try:
            return raw.decode(enc), raw
        except Exception:
            continue
    return raw.decode("utf-8", errors="ignore"), raw


def archive_ct_raw_txt(raw_name, raw_bytes, folder="ctfile_raw", keep=3):
    """把下载的城通原始 txt 按原字节存到 ctfile_raw/，只保留最新 keep 份（按存档时间淘汰最老）。"""
    import hashlib as _hl
    safe_base = os.path.basename(str(raw_name or "ctfile.txt"))
    safe_base = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", safe_base).strip() or "ctfile.txt"
    if not safe_base.lower().endswith(".txt"):
        safe_base += ".txt"

    os.makedirs(folder, exist_ok=True)
    existing = [f for f in os.listdir(folder) if f.lower().endswith(".txt")]
    # 内容完全一致的已存档过，不重复占一个保留名额
    already = False
    for f in existing:
        try:
            with open(os.path.join(folder, f), "rb") as ef:
                if _hl.sha256(ef.read()).digest() == _hl.sha256(raw_bytes).digest():
                    already = True
                    break
        except Exception:
            pass

    if not already:
        ts_prefix = time.strftime("%Y-%m-%d_%H%M%S", time.gmtime(time.time() + 8 * 3600))
        target = os.path.join(folder, f"{ts_prefix}_{safe_base}")
        n = 1
        base_target = target
        while os.path.exists(target):
            stem, ext = os.path.splitext(base_target)
            target = f"{stem}_{n}{ext}"
            n += 1
        with open(target, "wb") as wf:
            wf.write(raw_bytes)
        print(f"  💾 城通原始 txt 已原样备份到 {target}（{len(raw_bytes)} 字节）")
        existing.append(os.path.basename(target))

    # 按文件名前缀时间排序，超出 keep 份时淘汰最老的
    all_txt = sorted(f for f in os.listdir(folder) if f.lower().endswith(".txt"))
    while len(all_txt) > keep:
        oldest = all_txt.pop(0)
        os.remove(os.path.join(folder, oldest))
        print(f"  🗑 城通原始备份超出 {keep} 份上限，已淘汰最旧文件: {oldest}")
    return all_txt


_TLS = threading.local()
_TLS_PROBES = 0


def _probe_session():
    if not hasattr(_TLS, "opener"):
        # 预筛专用 opener：限制最多 5 次重定向
        class _Redir(urllib.request.HTTPRedirectHandler):
            max_redirections = 5
        ctx = _ssl_ctx()
        op = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx), _Redir())
        op.addheaders = [("User-Agent", CT_UA), ("Accept", "*/*")]
        _TLS.opener = op
    return _TLS.opener


def probe_ct_candidate(u):
    """快速预筛：只读首 2KB，5秒超时；放行伪装图片接口，剔除死链/404/纯HTML导航页"""
    try:
        url = to_ascii_url(u)
        op = _probe_session()
        with op.open(urllib.request.Request(url, method="GET"), timeout=5) as resp:
            if resp.status not in (200, 206):
                return False
            try:
                chunk = resp.read1(2048) if hasattr(resp, "read1") else resp.read(2048)
            except Exception:
                return False
            if not chunk or len(chunk) < 10:
                return False
            head = chunk[:600].lstrip().lower()
            if (b"<html" in head or b"<!doctype html" in head) and b'"sites"' not in head and b'"lives"' not in head:
                return False
            return True
    except Exception:
        return False


def to_ascii_url(u):
    u = (u or "").strip()
    sp = urllib.parse.urlsplit(u)
    host = sp.hostname or ""
    try:
        host_ascii = host.encode("idna").decode("ascii")
    except Exception:
        host_ascii = host
    netloc = host_ascii
    if sp.port:
        netloc += f":{sp.port}"
    path = urllib.parse.quote(sp.path or "", safe="/%:@!$&'()*+,;=-._~")
    query = urllib.parse.quote(sp.query or "", safe="=&%?+/:@!$'()*,-._~")
    return urllib.parse.urlunsplit((sp.scheme, netloc, path, query, ""))


def discover_ctfile_sub(sub_url, known_canon, excludes, state, cfg=None):
    canon_fn, looks_fn, extract_fn = canon, url_looks_candidate, extract_urls_from_text
    cfg = cfg or {}
    prescreen_workers = int(cfg.get("prescreen_workers", 12))
    prescreen_budget = int(cfg.get("prescreen_budget", 600))

    m = re.search(r"(https?://(?:[\w-]+\.)?ctfile\.com)/(d|f)/([\w-]+)", sub_url)
    if not m:
        raise ValueError(f"无法解析城通链接: {sub_url}")
    referer_host = m.group(1).split("//", 1)[1]
    kind = "dir" if m.group(2) == "d" else "file"
    link_id = m.group(3)
    p_q = urllib.parse.parse_qs(urllib.parse.urlsplit(sub_url).query)
    passcode = (p_q.get("p") or [""])[0]

    st_ct = state.setdefault("ctfile", {}).setdefault("subs", {}).setdefault(sub_url, {"queue": [], "last_txt": ""})
    opener = _ct_opener(referer_host)
    api_base, ap = get_ct_access_pass(opener, kind, link_id, passcode)
    print(f"  🔐 城通验证通过（access_pass 有效期约24小时）")

    if kind != "dir":
        raise ValueError("当前城通订阅仅支持 /d/ 文件夹链接")

    rows = list_ct_dir(opener, api_base, link_id, passcode, ap)
    txt_rows = [r for r in rows if r.get("kind") == "file" and str(r.get("name") or "").lower().endswith(".txt")]
    txt_rows.sort(key=lambda r: (r.get("date_ts") or 0, str(r.get("date") or "")), reverse=True)
    if not txt_rows:
        print("  ⚠ 城通文件夹内未找到 .txt 文件")
        return list(st_ct.get("queue") or [])
    latest = txt_rows[0]
    txt_name = str(latest.get("name"))
    queue = [u for u in (st_ct.get("queue") or []) if canon_fn(u) not in known_canon]

    if st_ct.get("last_txt") == txt_name and queue:
        print(f"  📄 城通最新 txt 未变（{txt_name}），沿用上次预筛存活队列（剩余 {len(queue)} 个），不重复预筛")
        st_ct["queue"] = queue
        return queue

    print(f"  📄 城通最新 txt: {txt_name}（文件夹共 {len(txt_rows)} 个 txt，最新一期变动或队列已空，开始重新预筛）")
    txt_content, raw_txt_bytes = download_ct_txt(opener, api_base, link_id, passcode, ap, latest)
    try:
        archive_ct_raw_txt(txt_name, raw_txt_bytes)
    except Exception as ae:
        print(f"  ⚠ 城通原始 txt 存档失败（不影响后续抓源）: {ae}")
    all_urls = extract_fn(txt_content)
    cand, seen = [], set()
    for u in all_urls:
        cu = canon_fn(u)
        if not cu or cu in seen:
            continue
        seen.add(cu)
        if cu in known_canon or cu in state.get("bad", {}):
            continue
        if not looks_fn(cu):
            continue
        if any(k and k.lower() in cu.lower() for k in excludes):
            continue
        cand.append(cu)
    print(f"  🔎 文本去重后 {len(all_urls)} 个 URL，剔除已收录/黑名单/非接口后缀后剩 {len(cand)} 个待预筛")

    alive, checked = [], 0
    t0 = time.time()
    pre_deadline = time.time() + prescreen_budget
    unchecked = []
    with ThreadPoolExecutor(max_workers=prescreen_workers) as ex:
        futs = {}
        for u in cand:
            if time.time() > pre_deadline:
                unchecked.append(u)
                continue
            futs[ex.submit(probe_ct_candidate, u)] = u
        for fut in as_completed(futs):
            u = futs[fut]
            checked += 1
            try:
                if fut.result():
                    alive.append(u)
            except Exception:
                pass
            if checked % 200 == 0:
                print(f"     预筛进度 {checked}/{len(futs)}，存活 {len(alive)}，已用 {time.time()-t0:.0f}s")

    print(f"  ✅ 城通预筛完成：检测 {checked} 个，存活 {len(alive)} 个，未检完 {len(unchecked)} 个，耗时 {time.time()-t0:.0f}s")
    final_q, fseen = [], set()
    for u in alive + queue + unchecked:
        cu = canon_fn(u)
        if cu and cu not in fseen and cu not in known_canon:
            fseen.add(cu)
            final_q.append(u)
    st_ct.update({
        "last_txt": txt_name,
        "file_date_ts": latest.get("date_ts"),
        "queue": final_q,
        "prescreen_alive": len(alive),
        "prescreen_checked": checked,
        "updated": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(time.time() + 8 * 3600)),
    })
    return final_q


# ---------------- 抓取与校验 ----------------

def fetch_and_validate(url, name, deadline):
    """
    调用原生 process() 抓取并写文件；额外校验 JSON 含 sites 或 lives。
    若失败且是覆盖了本脚本自己管的旧文件，恢复旧文件快照；若是新建坏文件则删除。
    返回 (result_dict_for_list, status_tag)
    """
    ad = api_dl()
    fp = os.path.join("tvbox", ad._file_key(name) + ".json")
    old_bytes = None
    if os.path.exists(fp):
        with open(fp, "rb") as f:
            old_bytes = f.read()

    try:
        r = ad.process(name, [url], pref_url=url, global_deadline=deadline)
    except Exception as e:
        r = {"name": name, "status": "ERROR", "file": fp, "ok": False,
             "bytes": 0, "success_url": "", "note": name, "log": str(e)}

    ok_valid = False
    fail_reason = ""
    if r.get("ok"):
        try:
            obj = json.loads(open(fp, "r", encoding="utf-8").read())
            sites = obj.get("sites") if isinstance(obj, dict) else None
            lives = obj.get("lives") if isinstance(obj, dict) else None
            if (isinstance(sites, list) and len(sites) > 0) or (isinstance(lives, list) and len(lives) > 0):
                ok_valid = True
            else:
                fail_reason = "非点播/直播接口JSON"
        except Exception as e:
            fail_reason = f"JSON读取失败:{e}"
    else:
        fail_reason = r.get("status", "FAILED")

    # 多仓列表自动展开：不在 process 主结果里保留父文件，改为返回待展开子项
    expanded = []
    if not ok_valid and os.path.exists(fp):
        expanded = expand_multi_store_file(fp)

    if not ok_valid:
        if old_bytes is not None:
            with open(fp, "wb") as f:
                f.write(old_bytes)
        else:
            try:
                os.remove(fp)
            except OSError:
                pass
        r["ok"] = False
        r["fail_reason"] = fail_reason

    return r, ok_valid, expanded



def auto_count_by_src(state, src_tag):
    if src_tag == "ctfile":
        return sum(1 for m in state["auto"].values() if isinstance(m, dict) and m.get("src") == "ctfile")
    return sum(1 for m in state["auto"].values() if not (isinstance(m, dict) and m.get("src") == "ctfile"))

def main():
    os.makedirs("tvbox", exist_ok=True)
    fixed, subs, excludes = parse_sources_file()
    up_canon, reserved_files, old_list = load_upstream_info()
    state = load_state()

    print("=" * 62)
    print(f"  我的补充源抓取  固定源 {len(fixed)} 个，订阅源 {len(subs)} 个，排除词 {len(excludes)} 个")
    print("=" * 62)

    known_canon = set(up_canon)
    known_canon.update(canon(u) for u in state["names"].keys())

    other_subs = [s for s in subs if "ctfile.com" not in s.lower()]
    ct_subs = [s for s in subs if "ctfile.com" in s.lower()]

    # 1a) 普通订阅（GitHub/网页 txt）→ 放进 pending 队列（沿用原有上限）
    for sub in other_subs:
        try:
            if "github.com/" in sub:
                cands = discover_from_github_repo(sub, known_canon | {canon(u) for u in state["pending"]}, excludes)
            else:
                cands = discover_from_url(sub, known_canon | {canon(u) for u in state["pending"]}, excludes)
        except Exception as e:
            print(f"  ✗ 订阅读取失败（保留已有订阅结果）：{sub} -> {e}")
            continue
        added_q = 0
        for u in cands:
            cu = canon(u)
            if cu in known_canon or cu in state["pending"] or cu in state["bad"]:
                continue
            if auto_count_by_src(state, "general") >= MAX_AUTO_TOTAL:
                break
            state["pending"][u] = derive_name_from_url(u)
            known_canon.add(cu)
            added_q += 1
        print(f"    其中新增待测候选 {added_q} 个")

    # 1b) 城通网盘文件夹订阅：自动解验证 → 检查最新一期 txt → 有更新才快速预筛 → 按每天 80 个精测
    ct_picked = []
    for sub in ct_subs:
        ok_sub = True
        try:
            q_all = discover_ctfile_sub(sub, set(known_canon), excludes, state)
        except Exception as e:
            ok_sub = False
            print(f"  ✗ 城通订阅读取/预筛异常（尝试用上次剩余队列兜底）：{e}")
            st_old = (state.get("ctfile") or {}).get("subs", {}).get(sub) or {}
            q_all = list(st_old.get("queue") or [])
        picked, remain = [], []
        ct_seen = {canon(u) for u in state["auto"]}
        for u in q_all:
            cu = canon(u)
            if cu in known_canon or cu in state["bad"] or cu in ct_seen:
                continue
            if len(picked) < CT_DAILY_REFINE:
                picked.append(u)
                ct_seen.add(cu)
            else:
                remain.append(u)
        st_sub = state.get("ctfile", {}).get("subs", {}).get(sub)
        if st_sub is not None and (ok_sub or remain):
            st_sub["queue"] = remain
        for u in picked:
            ct_picked.append(u)
        print(f"  📥 城通本轮取出待精测 {len(picked)} 个，队列剩余 {len(remain)} 个（累计城通已收 {auto_count_by_src(state, 'ctfile')}/{CT_MAX_AUTO_TOTAL}）")

    # 2) 组装本轮抓取任务：fixed / ct_new / new / auto（auto 带 src=ctfile 区分上限）
    tasks = []
    scheduled_canon = set()
    reserved_plus = set(reserved_files)

    for name_hint, url in fixed:
        cu = canon(url)
        name = allocate_name(url, name_hint, state, reserved_plus)
        reserved_plus.add(api_dl()._file_key(name) + ".json")
        tasks.append((url, name, "fixed"))
        scheduled_canon.add(cu)

    for url in ct_picked:
        cu = canon(url)
        if cu in scheduled_canon or cu in state["bad"]:
            continue
        name = allocate_name(url, derive_name_from_url(url), state, reserved_plus)
        reserved_plus.add(api_dl()._file_key(name) + ".json")
        tasks.append((url, name, "ct_new"))
        scheduled_canon.add(cu)

    new_count = 0
    for url, hint in list(state["pending"].items()):
        if new_count >= MAX_NEW_PER_RUN:
            break
        cu = canon(url)
        if cu in scheduled_canon:
            state["pending"].pop(url, None)
            continue
        name = allocate_name(url, hint, state, reserved_plus)
        reserved_plus.add(api_dl()._file_key(name) + ".json")
        tasks.append((url, name, "new"))
        scheduled_canon.add(cu)
        new_count += 1

    gen_auto_n, ct_auto_n = 0, 0
    for url, meta in list(state["auto"].items()):
        is_ct = isinstance(meta, dict) and meta.get("src") == "ctfile"
        if is_ct:
            ct_auto_n += 1
            if ct_auto_n > CT_MAX_AUTO_TOTAL:
                continue
        else:
            gen_auto_n += 1
            if gen_auto_n > MAX_AUTO_TOTAL:
                continue
        cu = canon(url)
        if cu in scheduled_canon:
            continue
        hint = meta.get("name") if isinstance(meta, dict) else derive_name_from_url(url)
        name = allocate_name(url, hint, state, reserved_plus)
        reserved_plus.add(api_dl()._file_key(name) + ".json")
        tasks.append((url, name, "auto"))
        scheduled_canon.add(cu)

    deadline = time.time() + TOTAL_BUDGET
    n_fixed = sum(1 for t in tasks if t[2] == "fixed")
    n_ct_new = sum(1 for t in tasks if t[2] == "ct_new")
    n_auto = sum(1 for t in tasks if t[2] == "auto")
    print(f"\n🚀 本轮计划任务：固定 {n_fixed}，城通新精测 {n_ct_new}，普通新候选 {new_count}，已收自动刷新 {n_auto}")

    ok_results = []
    stats = {"fixed_ok": 0, "auto_ok": 0, "new_ok": 0, "ct_new_ok": 0, "fail": 0}
    expand_queue = []
    expand_canon = set(scheduled_canon) | {canon(u) for u in state["auto"]}

    def run_one(item):
        url, name, kind = item
        per_sec = 20 if kind == "auto" else 35
        r, ok_valid, expanded = fetch_and_validate(url, name, min(deadline, time.time() + per_sec))
        return item, r, ok_valid, expanded

    def handle_result(item, r, ok_valid, expanded):
        url, name, kind = item
        state["pending"].pop(url, None)
        today = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 8 * 3600))
        if ok_valid:
            ok_results.append(r)
            if kind == "fixed":
                stats["fixed_ok"] += 1
            elif kind == "auto":
                stats["auto_ok"] += 1
            elif kind == "ct_new":
                stats["ct_new_ok"] += 1
                if auto_count_by_src(state, "ctfile") < CT_MAX_AUTO_TOTAL:
                    state["auto"][url] = {"name": name, "src": "ctfile", "added": today}
                state["bad"].pop(url, None)
            else:
                stats["new_ok"] += 1
                if auto_count_by_src(state, "general") < MAX_AUTO_TOTAL:
                    m_new = {"name": name, "added": today}
                    state["auto"][url] = m_new
                state["bad"].pop(url, None)
            print(f"  ✅ 收录/更新成功 [{name}] ({kind})")
        else:
            stats["fail"] += 1
            print(f"  ✗ 未通过校验 [{name}] 原因={r.get('fail_reason', '')} ({kind})")
            if kind in ("new", "ct_new"):
                state["bad"][url] = today
        if len(state["bad"]) > 5000:
            for k_old in list(state["bad"].keys())[: len(state["bad"]) - 5000]:
                state["bad"].pop(k_old, None)
        for cname, curl in expanded:
            ccu = canon(curl)
            if ccu in expand_canon or ccu in up_canon or ccu in state["bad"]:
                continue
            if any(k and k.lower() in curl.lower() for k in excludes):
                continue
            expand_canon.add(ccu)
            if len(expand_queue) < MAX_NEW_PER_RUN:
                expand_queue.append((curl, f"{name}_{cname}"[:28]))

    # 先跑固定 + 新候选（保证每日新收录名额优先用掉），再刷已收自动源（超预算留明天，旧备份不丢）
    first_batch = [t for t in tasks if t[2] in ("fixed", "ct_new", "new")]
    auto_batch = [t for t in tasks if t[2] == "auto"]

    for batch_label, batch in (("固定与新候选", first_batch), ("已收自动源刷新", auto_batch)):
        if not batch:
            continue
        print(f"\n▶ 开始批次：{batch_label}（{len(batch)} 个）")
        with ThreadPoolExecutor(max_workers=WORKERS) as ex:
            futures = {}
            for item in batch:
                if time.time() > deadline:
                    print("⏭ 整轮时间预算已用完，剩余自动刷新源保留旧备份，明日再刷")
                    break
                fut = ex.submit(run_one, item)
                futures[fut] = item
            for fut in as_completed(futures):
                item = futures[fut]
                try:
                    _, r, ok_valid, expanded = fut.result()
                except Exception as e:
                    url, name, kind = item
                    r = {"name": name, "status": "EXC", "ok": False, "fail_reason": str(e), "bytes": 0, "success_url": url}
                    ok_valid, expanded = False, []
                handle_result(item, r, ok_valid, expanded)

    # 处理多仓展开的子接口
    if expand_queue and time.time() <= deadline:
        extra = []
        for url, hint in expand_queue:
            if time.time() > deadline or len(extra) >= MAX_NEW_PER_RUN:
                break
            name = allocate_name(url, hint, state, reserved_plus)
            reserved_plus.add(api_dl()._file_key(name) + ".json")
            extra.append((url, name, "new"))
        if extra:
            print(f"\n📂 多仓展开额外补测 {len(extra)} 个子接口…")
            with ThreadPoolExecutor(max_workers=WORKERS) as ex2:
                futs2 = {ex2.submit(run_one, it): it for it in extra if time.time() <= deadline}
                for fut in as_completed(futs2):
                    item = futs2[fut]
                    try:
                        _, r, ok_valid, _ = fut.result()
                    except Exception as e:
                        url, name, kind = item
                        r = {"name": name, "ok": False, "fail_reason": str(e), "bytes": 0, "success_url": url}
                        ok_valid = False
                    handle_result(item, r, ok_valid, [])
        for url, name in expand_queue:
            if url not in [u for u, _, _ in extra] and url not in state["auto"]:
                state["pending"][url] = name

    # 3) 合并进 list.txt（只收 ok=True，旧条目保留）
    print(f"\n📌 本轮成功校验 {len(ok_results)} 条，调用原生 list.txt 合并…")
    api_dl().update_list_txt(ok_results, path="list.txt")
    save_state(state)

    new_list = api_dl().load_list_txt("list.txt")
    ct_rem_total = sum(len(v.get("queue") or []) for v in (state.get("ctfile", {}).get("subs") or {}).values())
    print("\n" + "=" * 62)
    print(f"  完成！list.txt 总数：{len(old_list)} -> {len(new_list)}")
    print(f"  统计：固定源成功 {stats['fixed_ok']}，城通新收 {stats['ct_new_ok']}，普通新收 {stats['new_ok']}，已收自动刷新成功 {stats['auto_ok']}，未通过 {stats['fail']}")
    print(f"  城通待精测队列剩余：{ct_rem_total} 个；城通已收自动源 {auto_count_by_src(state, 'ctfile')}/{CT_MAX_AUTO_TOTAL}")
    print("=" * 62)


if __name__ == "__main__":
    main()
