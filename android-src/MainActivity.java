package com.heihei.tvapi;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.DialogInterface;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Bundle;
import android.text.Html;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

public class MainActivity extends Activity {
    WebView web;
    private FrameLayout mFrame;
    private LinearLayout mRoot;
    private LinearLayout mBar;
    private Button mGuideBtn;
    private boolean mNight;
    private volatile boolean mPageLoaded;

    public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        mPageLoaded = false;
        applyChromeTheme();

        FrameLayout frame = new FrameLayout(this);
        frame.setBackgroundColor(Color.rgb(0xee, 0xf2, 0xf7));

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.rgb(0xee, 0xf2, 0xf7));

        web = new WebView(this);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(true);
        s.setBuiltInZoomControls(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
        if (Build.VERSION.SDK_INT >= 29) {
            try { s.setForceDark(WebSettings.FORCE_DARK_OFF); } catch (Exception e) {}
        }
        web.setBackgroundColor(Color.rgb(0xee, 0xf2, 0xf7));
        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView view, String url) {
                super.onPageFinished(view, url);
                mPageLoaded = true;
                injectHeaderExtras();
                view.postDelayed(new Runnable() {
                    public void run() { injectHeaderExtras(); }
                }, 1200);
                view.postDelayed(new Runnable() {
                    public void run() { injectHeaderExtras(); }
                }, 2500);
            }
        });
        root.addView(web, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));

        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setPadding(Util.dp(this, 7), Util.dp(this, 6), Util.dp(this, 7), Util.dp(this, 8));
        bar.setBackgroundColor(Color.WHITE);
        bar.setGravity(Gravity.CENTER_VERTICAL);

        String[] titles = {"⚡ 测速", "📺 推送换源", "🎬 投屏", "🚀 拉起猫影视"};
        int[] colors = {Util.BLUE, Util.BLUE, Util.BLUE, Util.BLUE};
        for (int i = 0; i < 4; i++) {
            final int idx = i;
            Button b = new Button(this);
            b.setText(titles[i]);
            b.setTextSize(11.5f);
            b.setTextScaleX(0.92f);
            b.setTextColor(Color.WHITE);
            b.setAllCaps(false);
            b.setSingleLine(true);
            b.setGravity(Gravity.CENTER);
            b.setPadding(2, 0, 2, 0);
            b.setMinWidth(0);
            b.setMinimumWidth(0);
            b.setMinHeight(0);
            b.setMinimumHeight(0);
            b.setBackground(Util.btnBg(colors[i], this));
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, Util.dp(this, 46), 1f);
            if (i > 0) lp.setMargins(Util.dp(this, 5), 0, 0, 0);
            bar.addView(b, lp);
            b.setOnClickListener(new View.OnClickListener() {
                public void onClick(View v) {
                    if (idx == 0) startActivity(new android.content.Intent(MainActivity.this, SpeedActivity.class));
                    else if (idx == 1) startActivity(new android.content.Intent(MainActivity.this, PushActivity.class));
                    else if (idx == 2) startActivity(new android.content.Intent(MainActivity.this, CastActivity.class));
                    else Util.launchSavedApp(MainActivity.this, false);
                }
            });
            if (i == 3) {
                b.setOnLongClickListener(new View.OnLongClickListener() {
                    public boolean onLongClick(View v) {
                        Util.launchSavedApp(MainActivity.this, true);
                        return true;
                    }
                });
            }
        }
        root.addView(bar, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        frame.addView(root, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        // 右上角原生「使用说明」按钮（左上角已有网页自带「切换全能版」，左右对称）
        Button guideBtn = new Button(this);
        guideBtn.setText("使用说明");
        guideBtn.setTextSize(11.5f);
        guideBtn.setTextColor(Util.BLUE);
        guideBtn.setSingleLine(true);
        guideBtn.setGravity(Gravity.CENTER);
        guideBtn.setPadding(Util.dp(this, 10), 0, Util.dp(this, 10), 0);
        guideBtn.setMinWidth(0);
        guideBtn.setMinimumWidth(0);
        guideBtn.setMinHeight(0);
        guideBtn.setMinimumHeight(0);
        GradientDrawable pill = Util.round(Color.WHITE, this, 18);
        pill.setStroke(Util.dp(this, 1), Color.rgb(0x4a, 0x9e, 0xff));
        guideBtn.setBackground(pill);
        FrameLayout.LayoutParams glp = new FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, Util.dp(this, 30), Gravity.TOP | Gravity.END);
        glp.setMargins(0, Util.dp(this, 10), Util.dp(this, 8), 0);
        frame.addView(guideBtn, glp);
        guideBtn.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                showGuideDialog();
            }
        });

        mFrame = frame;
        mRoot = root;
        mBar = bar;
        mGuideBtn = guideBtn;
        applyChromeTheme();
        setContentView(frame);
        web.loadUrl(Util.REPO);
        web.postDelayed(new Runnable() {
            public void run() { Updater.check(MainActivity.this, false); }
        }, 1500);
    }

    private boolean isNightMode() {
        try {
            android.app.UiModeManager um = (android.app.UiModeManager) getSystemService(android.content.Context.UI_MODE_SERVICE);
            if (um != null && um.getNightMode() == android.app.UiModeManager.MODE_NIGHT_YES) return true;
        } catch (Exception e) {}
        int mode = getResources().getConfiguration().uiMode & android.content.res.Configuration.UI_MODE_NIGHT_MASK;
        return mode == android.content.res.Configuration.UI_MODE_NIGHT_YES;
    }

    private void applyChromeTheme() {
        mNight = isNightMode();
        int bg = mNight ? Color.rgb(0x11, 0x15, 0x1c) : Color.rgb(0xee, 0xf2, 0xf7);
        int barBg = mNight ? Color.rgb(0x1a, 0x21, 0x2c) : Color.WHITE;
        try {
            getWindow().setStatusBarColor(bg);
            getWindow().setNavigationBarColor(barBg);
            if (Build.VERSION.SDK_INT >= 23) {
                getWindow().getDecorView().setSystemUiVisibility(mNight ? 0 : View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR);
            }
        } catch (Exception e) {}
        if (mFrame != null) mFrame.setBackgroundColor(bg);
        if (mRoot != null) mRoot.setBackgroundColor(bg);
        if (mBar != null) mBar.setBackgroundColor(barBg);
        if (web != null) web.setBackgroundColor(bg);
        if (mGuideBtn != null) {
            GradientDrawable pill = Util.round(barBg, this, 18);
            pill.setStroke(Util.dp(this, 1), Color.rgb(0x4a, 0x9e, 0xff));
            mGuideBtn.setBackground(pill);
        }
    }

    @Override
    public void onConfigurationChanged(android.content.res.Configuration newConfig) {
        super.onConfigurationChanged(newConfig);
        applyChromeTheme();
        if (mPageLoaded) injectHeaderExtras();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (isNightMode() != mNight) {
            applyChromeTheme();
            if (mPageLoaded) injectHeaderExtras();
        }
    }

    private void injectHeaderExtras() {
        final String ver = Updater.localVersionName(this);
        String js = "javascript:(function(){try{"
            + "document.body.style.paddingTop='6px';window.__tvNativeTheme='" + (mNight ? "dark" : "light") + "';if(window.__tvApplyTheme){window.__tvApplyTheme();}document.body.style.removeProperty('background');"
            + "var hb=document.querySelector('.header-block');"
            + "var h1=hb?hb.querySelector('h1'):null;"
            + "var sp=document.getElementById('header-title');"
            + "if(hb&&h1&&sp){"
            + "var v=document.getElementById('apk-ver-tag');"
            + "if(!v){v=document.createElement('div');v.id='apk-ver-tag';h1.parentNode.insertBefore(v,h1.nextSibling);}"
            + "v.style.cssText='text-align:center;font-size:11px;color:#7a8fa3;line-height:1.4;margin-top:2px;margin-bottom:4px;';"
            + "v.innerText='当前版本：v" + ver + "';"
            + "var rb=hb.getBoundingClientRect();var rs=sp.getBoundingClientRect();"
            + "if(rs.width>0&&rb.width>0){var sh=(rs.left-rb.left+rs.width/2)-rb.width/2;v.style.transform='translateX('+sh.toFixed(1)+'px)';}"
            + "}"
            + "}catch(e){}})();";
        web.loadUrl(js);
    }

    private void addGuideSection(LinearLayout box, String title, String bodyHtml) {
        TextView t = new TextView(this);
        t.setText(title);
        t.setTextSize(14.5f);
        t.setTextColor(Util.BLUE);
        t.setTypeface(null, android.graphics.Typeface.BOLD);
        LinearLayout.LayoutParams tp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        tp.setMargins(0, Util.dp(this, 10), 0, Util.dp(this, 3));
        box.addView(t, tp);

        TextView b = new TextView(this);
        if (Build.VERSION.SDK_INT >= 24) b.setText(Html.fromHtml(bodyHtml, Html.FROM_HTML_MODE_LEGACY));
        else b.setText(Html.fromHtml(bodyHtml));
        b.setTextSize(12.8f);
        b.setTextColor(Color.rgb(0x1e, 0x29, 0x3b));
        b.setLineSpacing(Util.dp(this, 2), 1.15f);
        box.addView(b);
    }

    private void showGuideDialog() {
        LinearLayout dlgRoot = new LinearLayout(this);
        dlgRoot.setOrientation(LinearLayout.VERTICAL);
        dlgRoot.setBackgroundColor(Color.WHITE);
        dlgRoot.setPadding(Util.dp(this, 16), Util.dp(this, 12), Util.dp(this, 16), Util.dp(this, 14));

        TextView title = new TextView(this);
        title.setText("我的TV源库 · 使用说明");
        title.setTextSize(16.5f);
        title.setTextColor(Util.DARK);
        title.setGravity(Gravity.CENTER);
        title.setTypeface(null, android.graphics.Typeface.BOLD);
        dlgRoot.addView(title);

        ScrollView sv = new ScrollView(this);
        sv.setVerticalScrollBarEnabled(true);
        LinearLayout content = new LinearLayout(this);
        content.setOrientation(LinearLayout.VERTICAL);
        sv.addView(content);

        addGuideSection(content, "⚡ 测速", "• <b>测接口源（自建仓）</b>：原生并发测你仓库里全部 .json 源（不受网页跨域限制），每个测 2 次取最快毫秒数并数站点数，按速度从快到慢排序。点任意源可选「复制并拉起猫影视」「推送到电视换源」「复制地址」。<br>• <b>测镜像线路</b>：测你自己主站 + 分流、全球、备份三到五共 6 条线路对当前源的快慢，自动挑最快的镜像。");
        addGuideSection(content, "📺 推送换源", "• 已预置好三台电视：客厅 <b>192.168.88.8:9978</b>、主卧 <b>192.168.88.35:9978</b>、次卧 <b>192.168.88.46:9978</b>（IP 和端口都能改、自动记忆）。<br>• 顶部有饭太硬 / 肥猫 / 摸鱼 / 王二小 / 潇洒快捷源按钮，也可以手动填任意 .json 或猫源 .js.md5 地址。<br>• <b>「🔍 自动搜索家里的猫影视」</b>：扫描你家网段的 9978 端口，专门识别 CatTV · 接口 网页，自动核对并填入电视卡片（不会把 8899 的沙发管家认成猫影视）。<br>• 推送指令用的是三台电视官方脚本里的真实格式（POST /action，do=setting，text + name），推完会直接显示 HTTP 状态或报错原因。");
        addGuideSection(content, "🎬 投屏", "• 粘贴一个 .mp4 / .m3u8 播放链接，一键推到客厅 / 主卧 / 次卧电视直接播放（用官方 do=push 指令，不换源）。");
        addGuideSection(content, "🚀 拉起猫影视", "• 先把当前源地址复制进剪贴板，再直接拉起你手机上的猫影视。<br>• 第一次会让你在列表里选一下你装的猫影视并永久记住；<b>长按底部「🚀 拉起猫影视」按钮</b>可以换绑其他 App。<br>• 拉起后在配置框里长按粘贴一下即可（安卓沙箱不允许普通 App 直接往另一个 App 输入框塞字）。");
        addGuideSection(content, "💡 使用小贴士", "• 推送换源或投屏前，手机要连家里 Wi-Fi，电视上的猫影视保持在前台运行。<br>• <b>推送换源</b>是换电视接口，<b>投屏</b>是推播放链接，两者互不冲突。<br>• App 每次打开会自动检查更新（已是最新版不弹窗）；下方也可手动检查更新。");

        LinearLayout.LayoutParams svp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Util.dp(this, 330));
        svp.setMargins(0, Util.dp(this, 8), 0, 0);
        dlgRoot.addView(sv, svp);

        // 说明下方固定操作栏：检查 App 更新 + 关闭
        LinearLayout btnRow = new LinearLayout(this);
        btnRow.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams brp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        brp.setMargins(0, Util.dp(this, 12), 0, 0);
        dlgRoot.addView(btnRow, brp);

        Button bUpd = new Button(this);
        bUpd.setText("检查 App 更新（当前 v" + Updater.localVersionName(this) + "）");
        bUpd.setTextSize(12.5f);
        bUpd.setTextColor(Color.WHITE);
        bUpd.setSingleLine(true);
        bUpd.setPadding(2, 0, 2, 0);
        bUpd.setMinWidth(0);
        bUpd.setMinimumWidth(0);
        bUpd.setMinHeight(0);
        bUpd.setMinimumHeight(0);
        bUpd.setBackground(Util.btnBg(Util.BLUE, this));

        Button bClose = new Button(this);
        bClose.setText("关闭");
        bClose.setTextSize(12.5f);
        bClose.setTextColor(Color.WHITE);
        bClose.setSingleLine(true);
        bClose.setPadding(2, 0, 2, 0);
        bClose.setMinWidth(0);
        bClose.setMinimumWidth(0);
        bClose.setMinHeight(0);
        bClose.setMinimumHeight(0);
        bClose.setBackground(Util.btnBg(Color.rgb(148, 163, 184), this));

        LinearLayout.LayoutParams ulp = new LinearLayout.LayoutParams(0, Util.dp(this, 42), 2.2f);
        btnRow.addView(bUpd, ulp);
        LinearLayout.LayoutParams clp = new LinearLayout.LayoutParams(0, Util.dp(this, 42), 1f);
        clp.setMargins(Util.dp(this, 10), 0, 0, 0);
        btnRow.addView(bClose, clp);

        final AlertDialog dlg = new AlertDialog.Builder(this).setView(dlgRoot).create();
        bUpd.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                dlg.dismiss();
                Updater.check(MainActivity.this, true);
            }
        });
        bClose.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { dlg.dismiss(); }
        });
        dlg.show();
        try { dlg.getWindow().setBackgroundDrawable(Util.round(Color.WHITE, this, 16)); } catch (Exception e) {}
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, android.content.Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        Updater.onActivityResult(this, requestCode);
    }

    @Override
    public void onBackPressed() {
        if (web != null && web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }
}
