#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
固定纯直播同步器：
读取自建 custom_live.txt，下载备份到 tvbox/live/<安全文件名>，并以固定名称合并写入 livelist.txt。
- 绝不修改上游脚本，也不改 index.html；
- 使用固定专属文件名，避免被上游扫描器的同名记录顶掉；
- 若某次下载临时失败但仓库已有备份，保留旧条目和旧备份。
"""
import os
import re
import ssl
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = os.path.dirname(os.path.abspath(__file__))
CFG_FILE = os.path.join(ROOT, "custom_live.txt")
LIVELIST = os.path.join(ROOT, "livelist.txt")
LIVE_DIR = os.path.join(ROOT, "tvbox", "live")
UA = "Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 okhttp/3.12.13"
SSL_CTX = ssl.create_default_context()


def to_ascii(u):
    try:
        p = urllib.parse.urlsplit(u.strip())
        host = p.netloc
        if "@" not in host:
            try:
                host = host.encode("idna").decode("ascii")
            except Exception:
                pass
        path = urllib.parse.quote(urllib.parse.unquote(p.path), safe="/%:@!$&'()*+,;=-._~")
        return urllib.parse.urlunsplit((p.scheme, host, path, p.query, ""))
    except Exception:
        return u


def safe_backup_name(name_hint, url, used):
    raw = name_hint or "固定直播"
    # 清理文件名非法/分隔符字符（尤其 | / \）
    clean = re.sub(r'[|/\\:*?"<>#\r\n]+', "_", raw).strip().strip(".")[:28] or "固定直播"
    ext = ".m3u" if url.lower().split("?")[0].endswith((".m3u", ".m3u8")) else ".txt"
    base = clean + ext
    i = 2
    while base in used:
        base = f"{clean}_{i}{ext}"
        i += 1
    return base


def fetch_live(u):
    try:
        req = urllib.request.Request(to_ascii(u), headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=15, context=SSL_CTX) as r:
            raw = r.read(8 * 1024 * 1024)
        if len(raw) < 50:
            return False, b"", "内容过短"
        txt = raw.decode("utf-8", errors="ignore")
        if "<html" in txt[:300].lower():
            return False, b"", "返回HTML网页"
        # 直播源特征：m3u 或 #genre# 或 逗号分隔含链接
        if not ("#EXTM3U" in txt[:300] or ",#genre#" in txt or ("," in txt and "http" in txt)):
            return False, b"", "不像直播列表格式"
        return True, raw, ""
    except Exception as e:
        return False, b"", f"{type(e).__name__}"


def main():
    os.makedirs(LIVE_DIR, exist_ok=True)
    entries = []
    for line in open(CFG_FILE, encoding="utf-8"):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if "," in s and not s.lower().startswith(("http://", "https://")):
            hint, u = s.split(",", 1)
            entries.append((hint.strip(), u.strip()))
        else:
            entries.append(("", s))

    used_names = set()
    planned = []
    used_fn = set()
    for hint, u in entries:
        fn = safe_backup_name(hint, u, used_fn)
        used_fn.add(fn)
        planned.append((hint, u, fn))

    def job(p):
        hint, u, fn = p
        ok, raw, why = fetch_live(u)
        return p, ok, raw, why

    results = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(job, p) for p in planned]
        for f in as_completed(futs):
            p, ok, raw, why = f.result()
            results[p[2]] = (p, ok, raw, why)

    # 读取旧 livelist.txt
    old_lines = []
    if os.path.exists(LIVELIST):
        old_lines = [l.strip() for l in open(LIVELIST, encoding="utf-8") if l.strip()]

    our_old = {}   # fn -> line
    others = []
    our_fns = {p[2] for p in planned}
    for l in old_lines:
        parts = l.split("|")
        fn = parts[0] if parts else ""
        if fn in our_fns:
            our_old[fn] = l
        else:
            others.append(l)

    new_our = []
    n_live_ok, n_keep = 0, 0
    today = time.strftime("%Y%m%d", time.gmtime(time.time() + 8 * 3600))
    for hint, u, fn in planned:
        p, ok, raw, why = results[fn]
        if ok:
            with open(os.path.join(LIVE_DIR, fn), "wb") as wf:
                wf.write(raw)
            sz = f"{len(raw)/1024:.1f}K"
            # 原始线路填用户清单原网址；来源标记“固定清单”
            line = f"{fn}|{today}|{sz}|{u}|固定清单|null|"
            new_our.append(line)
            n_live_ok += 1
            print(f"  ✅ 固定直播更新成功：{fn} <- {u} ({sz})")
        else:
            if fn in our_old:
                new_our.append(our_old[fn])
                n_keep += 1
                print(f"  ⚠ 下载失败保留旧备份：{fn} ({why})")
            else:
                print(f"  ✗ 首次下载失败暂无备份：{u} ({why})")

    # 自建固定直播放在列表最前面，方便在 App 直播页一眼看到
    final = new_our + others
    with open(LIVELIST, "w", encoding="utf-8") as f:
        f.write("\n".join(final) + ("\n" if final else ""))
    print(f"完成：固定直播 {n_live_ok} 更新 + {n_keep} 保留旧备份，livelist.txt 共 {len(final)} 行")


if __name__ == "__main__":
    main()
