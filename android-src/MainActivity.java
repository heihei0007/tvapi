package com.heihei.tvapi;

import android.app.Activity;
import android.graphics.Color;
import android.os.Build;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.LinearLayout;

public class MainActivity extends Activity {
    WebView web;

    public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        // 状态栏与网页背景 #eef2f7 融为一体（深色状态图标），底部导航栏与按钮栏同为白色
        try {
            getWindow().setStatusBarColor(Color.rgb(0xee, 0xf2, 0xf7));
            if (Build.VERSION.SDK_INT >= 23) {
                getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR);
            }
            getWindow().setNavigationBarColor(Color.WHITE);
        } catch (Exception e) {}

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
        web.setBackgroundColor(Color.rgb(0xee, 0xf2, 0xf7));
        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView view, String url) {
                super.onPageFinished(view, url);
                view.loadUrl("javascript:(function(){try{document.body.style.paddingTop='6px';document.body.style.background='#eef2f7';}catch(e){}})();");
            }
        });
        root.addView(web, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));

        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setPadding(Util.dp(this, 8), Util.dp(this, 6), Util.dp(this, 8), Util.dp(this, 8));
        bar.setBackgroundColor(Color.WHITE);
        bar.setGravity(Gravity.CENTER_VERTICAL);

        String[] titles = {"测速挑源", "推送换源", "投屏链接", "拉起猫影视"};
        int[] colors = {Util.BLUE, Util.BLUE, Util.TEAL, Util.BLUE};
        for (int i = 0; i < 4; i++) {
            final int idx = i;
            Button b = new Button(this);
            b.setText(titles[i]);
            b.setTextSize(12.5f);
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
            if (i > 0) lp.setMargins(Util.dp(this, 6), 0, 0, 0);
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
        setContentView(root);
        web.loadUrl(Util.REPO);
        web.postDelayed(new Runnable() { public void run() { Updater.check(MainActivity.this, false); } }, 1500);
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
