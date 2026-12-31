#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
独立猫源收集器（不排除 .md5，单独收集、单独校验、单独备份、单独生成列表）：
- 只处理以 .md5 结尾的猫源哈希地址：先取 .js.md5（32位hex MD5），再取同名 .js 脚本实算 MD5 比对；
- 仅 MD5 配对一致且内容非 HTML 的，原样字节备份到仓库 mao/ 目录（绝不改动 JS 内容，保证 MD5 持续有效）；
- 结果写入独立 mao_list.txt 和 custom_mao_state.json，绝不混入点播 list.txt（避免 App 点播测速把脚本当接口报错）；
- 已在库里的猫源每次复检：若本次网络临时超时但本地备份仍在，保留旧备份，不因一次波动丢源。
"""
import hashlib
import json
import os
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = os.path.dirname(os.path.abspath(__file__))
SOURCES_FILE = os.path.join(ROOT, "custom_sources.txt")
STATE_FILE = os.path.join(ROOT, "custom_mao_state.json")
MAO_DIR = os.path.join(ROOT, "mao")
LIST_FILE = os.path.join(ROOT, "mao_list.txt")
PAGES_MAO_BASE = "https://heihei0007.github.io/tvapi/mao/"

MAO_BUDGET = int(os.getenv("MAO_BUDGET") or "360")
MAX_NEW_VERIFY = int(os.getenv("MAO_MAX_NEW") or "80")  # 每轮最多新验证多少个候选猫源
WORKERS = 8
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"

# 额外保底种子：用户历史汇总里实测通过的猫源
SEED_MD5_URLS = [
    "https://cy-cat.pages.dev/index.js.md5",
    "https://9280.kstore.space/cat/index.js.md5",
    "https://9280.kstore.vip/cat/index.js.md5",
    "http://wexfnw:wexfnw@cat.999888987.xyz/index.js.md5",
    "http://wexfnw:wexfnw@cat.999888123.xyz/index.js.md5",
    "https://woleigedouer:woleigedouer@catpaw.douer.me/index.js.md5",
    "http://wexfnw:wexfnw@cat.xn--4kq62z5rby2qupq9ub.top/index.js.md5",
]

# 公开且确认含 .js.md5 猫源地址的原始清单（每日顺带扫描里面的 .md5 链接）
EXTRA_DISCOVERY_URLS = [
    "https://raw.githubusercontent.com/jixiejishu/tvboxinformation/main/T%26S.txt",
    "https://raw.githubusercontent.com/jixiejishu/tvboxinformation/main/T%26S.txtD",
    "https://raw.githubusercontent.com/jixiejishu/tvboxinformation/main/tvboxtools/jk/dxl/T%26S.txt",
    "https://raw.githubusercontent.com/jixiejishu/tvboxinformation/main/tvboxtools/jk/dan/%E5%8D%95%E7%BA%BF%E8%B7%AF.txt",
]

SSL_CTX = ssl.create_default_context()


def to_ascii_url(u):
    try:
        p = urllib.parse.urlsplit(u.strip())
        host = p.netloc.encode("idna").decode("ascii") if p.netloc else ""
        # netloc 里可能有 user:pass@host，encode idna 仅对纯域名更稳；若含中文域名用户密码，分开处理
        if "@" in p.netloc:
            auth, hpart = p.netloc.rsplit("@", 1)
            if ":" in hpart:
                h, port = hpart.split(":", 1)
                host = auth + "@" + h.encode("idna").decode("ascii") + ":" + port
            else:
                host = auth + "@" + hpart.encode("idna").decode("ascii")
        path = urllib.parse.quote(urllib.parse.unquote(p.path), safe="/%:@!$&'()*+,;=-._~")
        return urllib.parse.urlunsplit((p.scheme, host, path, p.query, ""))
    except Exception:
        return u


def http_get_bytes(url, max_bytes, timeout):
    u = to_ascii_url(url)
    hdrs = {"User-Agent": UA, "Accept": "*/*"}
    m = re.match(r'^(https?)://([^/@]+)@(.+)$', u)
    if m:
        scheme, userinfo, rest = m.groups()
        u = f"{scheme}://{rest}"
        import base64
        hdrs["Authorization"] = "Basic " + base64.b64encode(userinfo.encode("utf-8")).decode("ascii")
    req = urllib.request.Request(u, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as r:
        chunks = []
        total = 0
        while True:
            chunk = r.read(min(65536, max_bytes + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            if total > max_bytes:
                raise ValueError("内容超过大小上限")
        return b"".join(chunks), r.status


def canon_github_md5(u):
    # github.com/<o>/<r>/blob/<branch>/<path> -> raw.githubusercontent.com/...
    m = re.match(r"https?://github\.com/([^/]+)/([^/]+)/blob/([^/]+)/(.+)$", u)
    if m:
        o, r, b, p = m.groups()
        p = urllib.parse.quote(urllib.parse.unquote(p), safe="/%")
        return f"https://raw.githubusercontent.com/{o}/{r}/{b}/{p}"
    return u


def is_md5_url(u):
    low = u.split("?")[0].strip().lower()
    return low.endswith(".md5") and len(u) < 300 and "wudaozhe.net" not in u.lower()


def extract_md5_urls(text):
    if not text:
        return []
    raw = re.findall(r'https?://[^\s<>"\'`）)\]】，,]+', text)
    out, seen = [], set()
    for u in raw:
        u = u.rstrip("。；;，,")
        u = canon_github_md5(u)
        if is_md5_url(u):
            k = u.strip()
            if k not in seen:
                seen.add(k)
                out.append(k)
    return out


def gh_json(api_url, token):
    hdr = {"User-Agent": UA, "Accept": "application/vnd.github+json"}
    if token:
        hdr["Authorization"] = "Bearer " + token
    req = urllib.request.Request(api_url, headers=hdr)
    with urllib.request.urlopen(req, timeout=20, context=SSL_CTX) as r:
        return json.loads(r.read().decode("utf-8", errors="ignore"))


def read_subs():
    subs = []
    if os.path.exists(SOURCES_FILE):
        for line in open(SOURCES_FILE, encoding="utf-8"):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if s.startswith("订阅") and "," in s:
                u = s.split(",", 1)[1].strip()
                if u:
                    subs.append(u)
    return subs


def discover_candidates(deadline):
    """从 custom_sources.txt 的订阅（GitHub 仓库或文本列表）里收集 .js.md5 链接。"""
    cands = list(SEED_MD5_URLS)
    subs = read_subs()
    token = os.getenv("GITHUB_TOKEN", "").strip()
    for sub in subs:
        if time.time() > deadline:
            break
        if "ctfile.com" in sub.lower():
            # 城通文件夹留给点播方案C，这里不重复解网盘验证，节省预算
            continue
        try:
            if re.search(r"github\.com/([^/\s]+)/([^/\s#?]+)", sub):
                m = re.search(r"github\.com/([^/\s]+)/([^/\s#?]+)", sub)
                owner, repo = m.group(1), re.sub(r"\.git$", "", m.group(2))
                info = gh_json(f"https://api.github.com/repos/{owner}/{repo}", token)
                branch = info.get("default_branch", "main")
                tree = gh_json(f"https://api.github.com/repos/{owner}/{repo}/git/trees/{branch}?recursive=1", token)
                blobs = [x for x in tree.get("tree", []) if x.get("type") == "blob"]
                added = 0
                # A) 仓库自身就是 .js.md5 文件的（最多取 60 个）
                repo_md5_blobs = [x for x in blobs if x["path"].lower().endswith(".js.md5")]
                for x in repo_md5_blobs[:60]:
                    p = urllib.parse.quote(x["path"], safe="/")
                    u = f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{p}"
                    if u not in cands:
                        cands.append(u)
                        added += 1
                # B) README + 浅层疑似源列表 json/txt 中的 .md5 外链
                files_to_read = []
                for x in blobs:
                    p = x["path"]
                    lp = p.lower()
                    if "/" not in p and lp.endswith(".md"):
                        files_to_read.insert(0, p)
                    elif p.count("/") <= 2 and (lp.endswith(".txt") or lp.endswith(".json")) and not lp.endswith((".js.md5.json", "package.json")) and any(k in lp for k in ("source", "list", "index", "config", "tvbox", "json/", "t&s", "zb", "readme", "data")):
                        if (x.get("size") or 0) < 500000:
                            files_to_read.append(p)
                seen_f = set()
                picked_f = []
                for p in files_to_read:
                    if p not in seen_f:
                        seen_f.add(p)
                        picked_f.append(p)
                for p in picked_f[:18]:
                    if time.time() > deadline:
                        break
                    raw_u = f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{urllib.parse.quote(p, safe='/')}"
                    try:
                        raw_b, _ = http_get_bytes(raw_u, 800000, 12)
                        txt = raw_b.decode("utf-8", errors="ignore")
                        for u in extract_md5_urls(txt):
                            if u not in cands:
                                cands.append(u)
                                added += 1
                    except Exception:
                        continue
                print(f"  📦 仓库 {owner}/{repo}: 累计收集猫源候选（本次仓库贡献约 {added} 个）")
            else:
                raw_b, _ = http_get_bytes(sub, 3000000, 20)
                txt = raw_b.decode("utf-8", errors="ignore")
                found = extract_md5_urls(txt)
                before = len(cands)
                for u in found:
                    if u not in cands:
                        cands.append(u)
                print(f"  🔗 文本订阅 {sub[:60]}: 提取 .md5 {len(found)} 个（新 {len(cands)-before}）")
        except Exception as e:
            print(f"  ⚠ 订阅收集猫源异常（跳过不中断）：{sub[:60]} -> {e}")
    # 补充公开原始猫源清单
    for eu in EXTRA_DISCOVERY_URLS:
        if time.time() > deadline:
            break
        try:
            raw_b, _ = http_get_bytes(eu, 2000000, 15)
            txt = raw_b.decode("utf-8", errors="ignore")
            found = extract_md5_urls(txt)
            before = len(cands)
            for u in found:
                if u not in cands:
                    cands.append(u)
            print(f"  📄 补充清单 {eu[-35:]}: 提取 .md5 {len(found)} 个（新增 {len(cands)-before}）")
        except Exception as e:
            print(f"  ⚠ 补充清单读取跳过：{e}")

    # 去重保序
    return list(dict.fromkeys(cands))


def derive_label(url):
    try:
        p = urllib.parse.urlsplit(url)
        raw_netloc = p.netloc.split("@")[-1].split(":")[0]
        try:
            host = raw_netloc.encode("ascii").decode("idna")
        except Exception:
            host = raw_netloc
        raw_path = urllib.parse.unquote(p.path)
        m_gh = re.search(r"github(?:usercontent|\.com)/(?:\.\./)*raw/(?:https?://github\.com/)?([^/]+)/([^/]+)/[^/]+/(.+)", raw_path) if False else None
        # 优先提取 raw.githubusercontent.com/<owner>/<repo>/<branch>/<sub...>
        m_gh2 = re.search(r"raw\.githubusercontent\.com/([^/]+)/([^/]+)/([^/]+)/(.+)", raw_path)
        if m_gh2:
            o, r, br, rest = m_gh2.groups()
            segs = [x for x in rest.split("/") if x]
            if segs and segs[-1].lower().endswith((".md5", ".js")):
                segs = segs[:-1]
            if segs and segs[-1] in (r, "main", "refs", "heads"):
                segs = segs[:-1]
            tail = segs[-1] if segs else ""
            return (f"{o}/{tail}" if tail and tail.lower() != r.lower() else o + "/" + r)[:32]
        parts = [x for x in raw_path.split("/") if x]
        tail = ""
        if parts:
            last = parts[-1].replace(".md5", "").replace(".js", "")
            tail = parts[-2] if last in ("index", "cat", "main") and len(parts) >= 2 else last
        if not tail or tail.lower() in ("index", "cat"):
            return host[:32]
        return f"{host}·{tail}"[:32]
    except Exception:
        return url[:24]


def verify_one(md5_url):
    """校验 .js.md5 与同名 .js 配对。返回 (ok, info_dict_or_reason)"""
    try:
        h_bytes, status = http_get_bytes(md5_url, 4096, 10)
        s = h_bytes.decode("ascii", errors="ignore").strip().strip("'\"`").strip()
        m = re.search(r'[0-9a-fA-F]{32}', s)
        if not m:
            return False, "md5文件非32位哈希"
        expected = m.group(0).lower()
        # js_url：去掉末尾 .md5
        js_url = md5_url[:-4] if md5_url.lower().endswith(".md5") else md5_url
        js_raw, _ = http_get_bytes(js_url, 15 * 1024 * 1024, 18)
        if len(js_raw) < 200:
            return False, "JS内容过小"
        head_low = js_raw[:300].lstrip().lower()
        if head_low.startswith(b"<html") or b"<!doctype html" in head_low:
            return False, "返回HTML网页非JS"
        actual = hashlib.md5(js_raw).hexdigest()
        if actual != expected:
            return False, "MD5不匹配"
        return True, {"js_url": js_url, "js_raw": js_raw, "size": len(js_raw)}
    except Exception as e:
        return False, f"下载异常:{type(e).__name__}"


def size_fmt(n):
    if n < 1024:
        return f"{n}B"
    if n < 1024 * 1024:
        return f"{n/1024:.1f}K"
    return f"{n/1024/1024:.1f}M"


def run():
    os.makedirs(MAO_DIR, exist_ok=True)
    deadline = time.time() + MAO_BUDGET
    state = {"next_id": 1, "names": {}, "ok": {}, "bad": {}}
    if os.path.exists(STATE_FILE):
        try:
            old = json.load(open(STATE_FILE, encoding="utf-8"))
            for k in state:
                if k in old:
                    state[k] = old[k]
        except Exception:
            pass

    # 已知的 bad（内容型错误如 MD5 不匹配）在 30 天内不反复浪费预算？此处简单：新候选里跳过 bad
    print("🔎 开始收集 .js.md5 猫源候选…")
    disc_deadline = min(deadline, time.time() + min(90, MAO_BUDGET // 3))
    cands = discover_candidates(disc_deadline)
    print(f"📋 候选去重共 {len(cands)} 个")

    # 复检任务 = 已在 ok 中的；新测任务 = 不在 ok 且不在 bad 的（最多 MAX_NEW_VERIFY 个）
    recheck = [u for u in state["ok"] if u in state["names"]]
    new_list = []
    for u in cands:
        if u in state["ok"] or u in state["bad"]:
            continue
        new_list.append(u)
        if len(new_list) >= MAX_NEW_VERIFY:
            break
    targets = recheck + new_list
    print(f"🚀 本轮验证：复检已有 {len(recheck)} 个，新候选验证 {len(new_list)} 个（并发 {WORKERS}）")

    def alloc_file(u):
        if u in state["names"]:
            return state["names"][u]
        nid = state["next_id"]
        fname = f"cat_{nid:03d}.js"
        state["next_id"] = nid + 1
        state["names"][u] = fname
        return fname

    today = time.strftime("%Y%m%d", time.gmtime(time.time() + 8 * 3600))
    n_ok_new, n_ok_keep, n_fail = 0, 0, 0
    lock_msgs = []

    if targets:
        with ThreadPoolExecutor(max_workers=WORKERS) as ex:
            futs = {ex.submit(verify_one, u): u for u in targets}
            for fut in as_completed(futs):
                if time.time() > deadline:
                    # 剩余未完成结果仍尽力收取已返回的
                    pass
                u = futs[fut]
                try:
                    ok, info = fut.result()
                except Exception as e:
                    ok, info = False, str(e)
                if ok:
                    fname = alloc_file(u)
                    fp = os.path.join(MAO_DIR, fname)
                    # 原样字节写入，不改动任何字符
                    with open(fp, "wb") as wf:
                        wf.write(info["js_raw"])
                    with open(fp + ".md5", "w", encoding="ascii") as mf:
                        mf.write(hashlib.md5(info["js_raw"]).hexdigest())
                    label = state["ok"].get(u, {}).get("label") or derive_label(u)
                    state["ok"][u] = {
                        "file": fname,
                        "label": label,
                        "content_md5": info["js_raw"] and hashlib.md5(info["js_raw"]).hexdigest(),
                        "size": size_fmt(info["size"]),
                        "date": today,
                        "js_url": info["js_url"],
                    }
                    state["bad"].pop(u, None)
                    n_ok_new += 1
                else:
                    # 已有本地备份的旧源遇到临时网络失败：保留旧记录；若是新候选或明确 MD5 不匹配才记 bad
                    existing_fp = os.path.join(MAO_DIR, state["names"].get(u, ""))
                    transient = str(info).startswith("下载异常") or "超过" in str(info)
                    if u in state["ok"] and os.path.exists(existing_fp) and transient:
                        n_ok_keep += 1
                    else:
                        if u in state["ok"] and not transient:
                            # 明确 MD5 不匹配时删除旧备份避免放出坏源
                            try:
                                if os.path.exists(existing_fp):
                                    os.remove(existing_fp)
                            except OSError:
                                pass
                            state["ok"].pop(u, None)
                        state["bad"][u] = today
                        n_fail += 1

    # 写 mao_list.txt：文件名|YYYYMMDD|大小|原始.js.md5地址|显示标签|原始.js地址|（按内容 MD5 去重，同一内容的不同镜像只展示一行）
    rows = []
    seen_hash = set()
    ordered = sorted(state["ok"].items(), key=lambda kv: (kv[1].get("label", ""), kv[0]))
    for u, meta in ordered:
        fname = meta["file"]
        fp = os.path.join(MAO_DIR, fname)
        if os.path.exists(fp):
            raw_b = open(fp, "rb").read()
            chash = hashlib.md5(raw_b).hexdigest()
            if chash in seen_hash:
                continue
            seen_hash.add(chash)
            label = meta.get("label") or derive_label(u)
            rows.append(f"{fname}|{meta.get('date', today)}|{size_fmt(len(raw_b))}|{u}|{label}|{meta.get('js_url', u[:-4])}|")
    with open(LIST_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(rows) + ("\n" if rows else ""))
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)

    print(f"✅ 猫源汇总：可用备份共 {len(rows)} 个（本轮新通过/刷新成功 {n_ok_new}，失败 {n_fail}，保留旧备份 {n_ok_keep}），清单 -> mao_list.txt")


if __name__ == "__main__":
    run()
