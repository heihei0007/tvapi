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
import importlib
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote, urlsplit, urlunsplit

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)

CUSTOM_LIST_FILE = "custom_sources.txt"
STATE_FILE = "custom_auto_state.json"
WORKERS = int(os.getenv("CUSTOM_WORKERS") or "4")
TOTAL_BUDGET = int(os.getenv("CUSTOM_BUDGET") or "1500")  # 25 分钟整轮预算
MAX_NEW_PER_RUN = int(os.getenv("MAX_NEW_PER_RUN") or "35")  # 每天最多新测多少个候选
MAX_AUTO_TOTAL = int(os.getenv("MAX_AUTO_TOTAL") or "80")  # 自动订阅累计收录上限
MAX_SUB_CANDIDATES = 120  # 单个订阅源单次最多发现多少个候选进队列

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
            return s
        except Exception as e:
            print(f"⚠ 状态文件读取失败，重建：{e}")
    return {"names": {}, "auto": {}, "pending": {}, "bad": {}}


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

    # 1) 收集订阅新发现 → 放入 pending 待测队列（不直接污染列表，验证通过才进）
    for sub in subs:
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
            if len(state["auto"]) >= MAX_AUTO_TOTAL:
                break
            hint = derive_name_from_url(u)
            state["pending"][u] = hint
            known_canon.add(cu)
            added_q += 1
        print(f"    其中新增待测候选 {added_q} 个")

    # 2) 组装本轮抓取任务
    # A. 固定源（用户指定，URL 即使与上游重复也按用户意愿抓；但文件名避开上游防覆盖）
    tasks = []  # [(url, name, kind)] kind: fixed / auto / new
    scheduled_canon = set()
    reserved_plus = set(reserved_files)
    for name_hint, url in fixed:
        cu = canon(url)
        name = allocate_name(url, name_hint, state, reserved_plus)
        reserved_plus.add(api_dl()._file_key(name) + ".json")
        tasks.append((url, name, "fixed"))
        scheduled_canon.add(cu)

    # B. 已验证成功的自动订阅源（每天刷新，保持备份最新）
    for url, meta in list(state["auto"].items()):
        if len(state["auto"]) > MAX_AUTO_TOTAL:
            break
        cu = canon(url)
        if cu in scheduled_canon:
            continue
        name = allocate_name(url, meta.get("name"), state, reserved_plus)
        reserved_plus.add(api_dl()._file_key(name) + ".json")
        tasks.append((url, name, "auto"))
        scheduled_canon.add(cu)

    # C. 待测新候选（每天最多测 MAX_NEW_PER_RUN 个，防任务过长）
    deadline = time.time() + TOTAL_BUDGET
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

    print(f"\n🚀 本轮计划抓取 {len(tasks)} 个目标（固定 {sum(1 for t in tasks if t[2]=='fixed')}，已收自动 {sum(1 for t in tasks if t[2]=='auto')}，新测候选 {new_count}）")

    ok_results = []
    stats = {"fixed_ok": 0, "auto_ok": 0, "new_ok": 0, "fail": 0, "expanded_added": 0}
    expand_queue = []  # 从多仓父文件展开的子接口，本轮预算够就顺手测
    expand_canon = set(scheduled_canon) | {canon(u) for u in state["auto"]}
    idx_lock_tasks = list(tasks)

    def run_one(item):
        url, name, kind = item
        r, ok_valid, expanded = fetch_and_validate(url, name, deadline)
        return item, r, ok_valid, expanded

    def handle_result(item, r, ok_valid, expanded):
        nonlocal new_count
        url, name, kind = item
        cu = canon(url)
        state["pending"].pop(url, None)
        if ok_valid:
            ok_results.append(r)
            if kind == "fixed":
                stats["fixed_ok"] += 1
            elif kind == "auto":
                stats["auto_ok"] += 1
            else:
                stats["new_ok"] += 1
                if len(state["auto"]) < MAX_AUTO_TOTAL:
                    state["auto"][url] = {"name": name, "added": time.strftime("%Y-%m-%d", time.gmtime(time.time() + 8 * 3600))}
                state["bad"].pop(url, None)
            print(f"  ✅ 收录/更新成功 [{name}] ({kind})")
        else:
            stats["fail"] += 1
            print(f"  ✗ 未通过校验 [{name}] 原因={r.get('fail_reason', '')} ({kind})")
            if kind == "new":
                state["bad"][url] = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 8 * 3600))
                # bad 记录过多时只保留最近 300 条
                if len(state["bad"]) > 300:
                    for k_old in list(state["bad"].keys())[: len(state["bad"]) - 300]:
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

    # 先跑固定 + 已收自动，再跑新候选（新候选超预算自动放弃留到下轮）
    first_batch = [t for t in tasks if t[2] in ("fixed", "auto")]
    new_batch = [t for t in tasks if t[2] == "new"]

    for batch_label, batch in (("固定与已收录", first_batch), ("新候选与多仓展开", new_batch)):
        if not batch:
            continue
        with ThreadPoolExecutor(max_workers=WORKERS) as ex:
            futures = {}
            for item in batch:
                if time.time() > deadline:
                    print("⏭ 整轮时间预算已用完，剩余候选留待明天补测")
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
        if batch_label == "新候选与多仓展开":
            # 把多仓展开出的子接口继续跑一轮（共享剩余时间预算）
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
            # 多仓子接口里没跑完的存回 pending（名字已分配好）
            for url, name in expand_queue:
                if url not in [u for u, _, _ in extra] and url not in state["auto"]:
                    state["pending"][url] = name

    # 3) 用原生 update_list_txt 合并进 list.txt（只收 ok=True，旧条目保留）
    print(f"\n📌 本轮成功校验 {len(ok_results)} 条，调用原生 list.txt 合并…")
    api_dl().update_list_txt(ok_results, path="list.txt")
    save_state(state)

    new_list = api_dl().load_list_txt("list.txt")
    print("\n" + "=" * 62)
    print(f"  完成！list.txt 总数：{len(old_list)} -> {len(new_list)}")
    print(f"  统计：固定源成功 {stats['fixed_ok']}，已收自动源成功 {stats['auto_ok']}，新收自动源成功 {stats['new_ok']}，未通过 {stats['fail']}")
    print("=" * 62)


if __name__ == "__main__":
    main()
