#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
自建网页补丁（幂等）：
1) 在顶部「点播、直播、下载」一排加入「猫源」tab（放在直播与下载之间），读取独立 mao_list.txt；
2) 把「下载 -> 本站APP」的侧边图标改为自建 icon-512.png，链接固定指向自建的 cy/本站APP.json。
本文件不在上游同步白名单内，不会被 23:30 上游同步覆盖；上游同步后由 自动同步上游.yml 自动调用本脚本重做补丁。
"""
import json
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(ROOT, "config.json")
INDEX_PATH = os.path.join(ROOT, "index.html")

MAO_PANEL_HTML = (
    '      <div class="tab-panel" id="mao-panel">\n'
    '        <div class="api-list" id="maoListContainer">\n'
    '          <div class="loading" id="maoLoading">⏳ 正在加载猫源列表...</div>\n'
    '        </div>\n'
    '      </div>\n\n'
)

MAO_JS = r"""    let rawMaoText = null;
    async function renderMaoList() {
      const container = document.getElementById('maoListContainer');
      if (!container) return;
      try {
        if (typeof SEARCH_CFG !== 'undefined') {
          if (SEARCH_CFG.selectors) SEARCH_CFG.selectors.mao = '#maoListContainer .api-item';
          if (Array.isArray(SEARCH_CFG.searchableTabs) && SEARCH_CFG.searchableTabs.indexOf('mao') < 0) SEARCH_CFG.searchableTabs.push('mao');
          if (Array.isArray(SEARCH_CFG.searchableTabsFull) && SEARCH_CFG.searchableTabsFull.indexOf('mao') < 0) SEARCH_CFG.searchableTabsFull.push('mao');
        }
        const res = await fetch('mao_list.txt?t=' + Date.now() + '&r=' + Math.random(), { cache: 'no-store' });
        if (!res.ok) throw new Error('HTTP ' + res.status);
        rawMaoText = await res.text();
        const items = rawMaoText.trim().split('\n').filter(l => l.trim()).map(line => {
          const p = line.split('|').map(s => s.trim());
          if (!p[0] || !p[3]) return null;
          const md5Url = p[3];
          const jsUrl = p[5] || (md5Url.toLowerCase().endsWith('.md5') ? md5Url.slice(0, -4) : md5Url);
          const backupUrl = 'https://heihei0007.github.io/tvapi/mao/' + p[0];
          let disp = p[4] && p[4] !== 'null' ? p[4] : '';
          if (!disp) {
            try { const uu = new URL(md5Url); disp = uu.hostname + ' · ' + p[0].replace(/\.js$/i, ''); } catch (_) { disp = p[0].replace(/\.js$/i, ''); }
          }
          return { file: p[0], name: disp, date: p[1] || '', size: p[2] || '', md5Url: md5Url, jsUrl: jsUrl, backupUrl: backupUrl };
        }).filter(Boolean);
        if (!items.length) {
          container.innerHTML = '<div class="error-msg">⚠️ 猫源列表暂无已验证条目（每日自动抓取并通过 index.js MD5 校验后显示）</div>';
          return;
        }
        let html = '';
        items.forEach(it => {
          const isNew = typeof isRecent === 'function' && isRecent(it.date);
          let lines = renderUrlLine('原始猫源(.js.md5)', it.md5Url);
          lines += renderUrlLine('原始 JS', it.jsUrl);
          lines += renderUrlLine('自建备份 JS', it.backupUrl);
          lines += renderUrlLine('自建猫源(.js.md5)', it.backupUrl + '.md5');
          const dateHtml = it.date ? `<span class="${isNew ? 'badge-new' : 'badge-old'}">验证备份 ${typeof formatDateToChinese === 'function' ? formatDateToChinese(it.date) : it.date}</span>` : '';
          const sizeHtml = it.size ? `&nbsp;&nbsp;${it.size}` : '';
          html += `<div class="api-item" data-name="${it.name.toLowerCase()} ${it.md5Url.toLowerCase()}">
            <div class="api-item-header">
              <div class="api-item-name" title="${it.name}">${it.name}</div>
              <div class="api-item-meta">${dateHtml}${sizeHtml}</div>
            </div>
            <div class="api-item-urls">${lines}</div>
          </div>`;
        });
        container.innerHTML = html;
      } catch (err) {
        container.innerHTML = `<div class="error-msg">❌ 猫源列表加载失败：${err.message || err}（请确认 mao_list.txt 已生成）</div>`;
      }
    }

"""


DL_FIX_JS = r"""    // ==== 自建下载页点击修复（App WebView 不支持 target=_blank 与 apk 下载监听）====
    function initDlClickFix() {
      if (window.__dlClickFixInited) return;
      window.__dlClickFixInited = true;

      const st = document.createElement('style');
      st.textContent = `
        .dl-copy-btn { flex-shrink:0; height:32px; padding:0 9px; margin-left:6px; border-radius:30px; border:1px solid #cfe4ff; background:#f2f8ff; color:#4a9eff; font-size:.68rem; cursor:pointer; line-height:1; }
        .dl-copy-btn:active { background:#dff0ff; }
        .dl-tip-toast { position:fixed; left:50%; bottom:84px; transform:translateX(-50%); z-index:99999; max-width:88%; background:rgba(15,32,52,.92); color:#fff; font-size:12.5px; line-height:1.5; padding:10px 14px; border-radius:10px; box-shadow:0 6px 20px rgba(0,0,0,.2); display:none; }
      `;
      document.head.appendChild(st);

      const isAppWV = () => {
        const ua = navigator.userAgent || '';
        return /Android/i.test(ua) && (/; wv\)/i.test(ua) || /Version\/4\.0/i.test(ua));
      };

      let toastTimer = null;
      function showToast(msg, ms) {
        let t = document.getElementById('dlFixToast');
        if (!t) {
          t = document.createElement('div');
          t.id = 'dlFixToast';
          t.className = 'dl-tip-toast';
          document.body.appendChild(t);
        }
        t.textContent = msg;
        t.style.display = 'block';
        clearTimeout(toastTimer);
        toastTimer = setTimeout(() => { t.style.display = 'none'; }, ms || 3800);
      }

      function doCopy(url, btn) {
        const done = () => {
          if (!btn) return;
          const old = btn.textContent;
          btn.textContent = '已复制✓';
          setTimeout(() => { btn.textContent = old; }, 1500);
        };
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(url).then(done).catch(() => { fallbackCopy(url); done(); });
        } else {
          fallbackCopy(url); done();
        }
      }

      function fallbackCopy(text) {
        const inp = document.createElement('textarea');
        inp.value = text;
        inp.style.position = 'fixed';
        inp.style.opacity = '0';
        document.body.appendChild(inp);
        inp.focus(); inp.select();
        try { document.execCommand('copy'); } catch (_) {}
        document.body.removeChild(inp);
      }

      function toIntentUrl(url) {
        const m = url.match(/^https?:\/\/(.+)$/i);
        if (!m) return url;
        const scheme = url.toLowerCase().indexOf('https:') === 0 ? 'https' : 'http';
        return 'intent://' + m[1] + '#Intent;scheme=' + scheme + ';action=android.intent.action.VIEW;end';
      }

      // 捕获阶段拦截（优先级高于卡片自身跳转）
      document.addEventListener('click', function (e) {
        const panel = document.getElementById('download-panel');
        if (!panel) return;
        const copyBtn = e.target.closest && e.target.closest('.dl-copy-btn');
        if (copyBtn && panel.contains(copyBtn)) {
          e.preventDefault();
          e.stopPropagation();
          doCopy(copyBtn.getAttribute('data-url') || '', copyBtn);
          return;
        }
        const a = e.target.closest && e.target.closest('#download-panel a.download-card, #download-panel a.online-item');
        if (!a || !panel.contains(a)) return;
        const href = a.getAttribute('href') || '';
        if (!href || href === '#' || !/^https?:\/\//i.test(href)) return;

        // 普通电脑/手机浏览器不拦截，保留原有 target="_blank" 新标签页行为
        if (!isAppWV()) return;

        e.preventDefault();
        e.stopPropagation();

        // .apk 直链：WebView 无 DownloadListener，交给系统外部浏览器下载（用隐藏 iframe 避免本页报错）
        if (/\.apk($|[?#])/i.test(href)) {
          const iu = toIntentUrl(href);
          const ifr = document.createElement('iframe');
          ifr.style.display = 'none';
          ifr.src = iu;
          document.body.appendChild(ifr);
          setTimeout(() => { try { ifr.remove(); } catch (_) {} }, 3000);
          showToast('已尝试调起系统浏览器下载安装包；若未开始下载，请点卡片上的「复制」按钮后粘贴到浏览器下载。', 5500);
        } else {
          // 普通网页：在当前窗口打开（App 已支持按手机返回键 web.goBack() 退回列表）
          window.location.href = href;
        }
      }, true);

      // 给下载页每张卡片补上「复制」小按钮（App 内兜底，正常浏览器也可用）
      function decorateCards() {
        document.querySelectorAll('#download-panel .download-card, #download-panel a.online-item').forEach(el => {
          if (el.querySelector('.dl-copy-btn')) return;
          const href = el.getAttribute('href') || '';
          if (!/^https?:/i.test(href)) return;
          const b = document.createElement('button');
          b.type = 'button';
          b.className = 'dl-copy-btn';
          b.setAttribute('data-url', href);
          b.textContent = '复制';
          el.appendChild(b);
        });
      }

      const dlPanel = document.getElementById('download-panel');
      if (dlPanel && typeof MutationObserver !== 'undefined') {
        new MutationObserver(() => decorateCards()).observe(dlPanel, { childList: true, subtree: true });
      }
      decorateCards();
      window.addEventListener('load', decorateCards);
      setTimeout(decorateCards, 1500);
      setTimeout(decorateCards, 3500);
    }
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', initDlClickFix);
    } else {
      initDlClickFix();
    }

"""


def patch_config():
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    changed = False

    tabs = cfg.get("tabs")
    if isinstance(tabs, list):
        tabs = [t for t in tabs if not (isinstance(t, dict) and t.get("id") == "mao")]
        insert_idx = len(tabs)
        for i, t in enumerate(tabs):
            if isinstance(t, dict) and t.get("id") == "live":
                insert_idx = i + 1
                break
            if isinstance(t, dict) and t.get("id") == "download" and insert_idx == len(tabs):
                insert_idx = i
        tabs.insert(insert_idx, {"id": "mao", "label": "猫源"})
        if tabs != cfg.get("tabs"):
            cfg["tabs"] = tabs
            changed = True

    ds = cfg.get("downloadSources")
    if isinstance(ds, list):
        new_item = {
            "name": "本站APP",
            "url": "cy/本站APP.json",
            "icon": "icon-512.png",
            "description": "我的TV源库官方客户端",
            "type": "online",
        }
        rest = [x for x in ds if not (isinstance(x, dict) and ("本站" in str(x.get("name", "")) or x.get("url") == "cy/本站APP.json"))]
        cfg["downloadSources"] = [new_item] + rest
        if cfg["downloadSources"] != ds:
            changed = True

    if changed:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    return changed


def patch_index():
    with open(INDEX_PATH, "r", encoding="utf-8") as f:
        h = f.read()
    orig = h

    # 统一收藏夹 favicon 与苹果触控图标为自建小电视图标，清除上游 vip/jueson.jpg 等旧图标标签
    import re as _re
    _head_start = h.find("<head>")
    _head_end = h.find("</head>")
    if _head_start == -1 or _head_end == -1 or _head_end < _head_start:
        raise RuntimeError("未找到完整 head 标签，无法修正 favicon")
    _p0 = _head_start + len("<head>")
    _head_inner = h[_p0:_head_end]
    _clean_inner = _re.sub(r'<link\b[^>]*\brel=["\'][^"\']*icon[^"\']*["\'][^>]*>', '', _head_inner, flags=_re.I)
    _icon_tags = ('<link rel="icon" type="image/png" sizes="192x192" href="icon-192.png?v=20270101">'
                  '<link rel="shortcut icon" href="favicon.ico?v=20270101">'
                  '<link rel="apple-touch-icon" sizes="180x180" href="icon-180.png?v=20270101">'
                  '<link rel="apple-touch-icon-precomposed" sizes="180x180" href="apple-touch-icon-precomposed.png?v=20270101">')
    h = h[:_p0] + _icon_tags + _clean_inner + h[_head_end:]


    if 'id="mao-panel"' not in h:
        anchor = '<div class="tab-panel" id="download-panel">'
        if anchor in h:
            h = h.replace(anchor, MAO_PANEL_HTML + anchor, 1)
        else:
            raise RuntimeError("未找到 download-panel 锚点，无法插入猫源面板 HTML")

    if "function renderMaoList(" not in h:
        js_anchor = "    async function renderDownloads() {"
        if js_anchor in h:
            h = h.replace(js_anchor, MAO_JS + js_anchor, 1)
        else:
            alt = "    function showPanel(tabId) {"
            if alt not in h:
                raise RuntimeError("未找到 renderDownloads/showPanel 锚点")
            h = h.replace(alt, MAO_JS + alt, 1)

    if "function initDlClickFix(" not in h:
        js_anchor = "    async function renderDownloads() {"
        if js_anchor in h:
            h = h.replace(js_anchor, DL_FIX_JS + js_anchor, 1)
        else:
            raise RuntimeError("未找到 renderDownloads 锚点插入下载页点击修复")

    hook = "if (tabId === 'mao') renderMaoList();"
    if hook not in h:
        live_hook = "      if (tabId === 'live') renderLiveList();"
        if live_hook not in h:
            raise RuntimeError("未找到 live render hook 锚点")
        h = h.replace(live_hook, live_hook + "\n      " + hook, 1)

    # 兜底：若用户本地存储记住的 tab 被移除或初次进入，默认 active 仍由 TABS[0] 决定，无需改动
    if h != orig:
        with open(INDEX_PATH, "w", encoding="utf-8") as f:
            f.write(h)
    return h != orig


if __name__ == "__main__":
    c1 = patch_config()
    c2 = patch_index()
    print(f"[custom_site_patch] config修改={c1}, index修改={c2} 完成")
