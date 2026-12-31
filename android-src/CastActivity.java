package com.heihei.tvapi;

import android.app.Activity;
import android.graphics.Color;
import android.os.Bundle;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import java.util.HashMap;
import java.util.Map;

public class CastActivity extends Activity {
    EditText urlE;
    TextView status;

    public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        Util.applyBars(this, Color.rgb(245, 247, 251), Color.rgb(245, 247, 251));
        ScrollView sv = new ScrollView(this);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.rgb(245, 247, 251));
        int pad = Util.dp(this, 12);
        root.setPadding(pad, Util.dp(this, 6), pad, pad);
        sv.addView(root);

        TextView title = new TextView(this);
        title.setText("🎬 把视频链接投屏到电视直接播放（不换源）");
        title.setTextSize(16);
        title.setTextColor(Util.DARK);
        title.setPadding(0, 0, 0, Util.dp(this, 10));
        root.addView(title);

        urlE = new EditText(this);
        urlE.setText(Util.prefs(this).getString("last_cast", ""));
        urlE.setHint("粘贴视频播放网址，例如 https://xxx/video.mp4 或 m3u8");
        urlE.setTextSize(14);
        root.addView(urlE, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Util.dp(this, 50)));

        status = new TextView(this);
        status.setTextSize(13);
        status.setTextColor(Util.GRAY);
        status.setPadding(0, Util.dp(this, 10), 0, Util.dp(this, 10));
        status.setText("指令为猫影视官方 do=push（只播放指定视频，不影响你的接口源）");
        root.addView(status);

        for (int i = 0; i < 3; i++) {
            final int idx = i;
            final String name = Util.prefs(this).getString("tv_name_" + i, Util.tvDefaultName(i));
            final String ip = Util.prefs(this).getString("tv_ip_" + i, Util.tvDefaultIp(i));
            final String port = Util.prefs(this).getString("tv_port_" + i, "9978");
            Button b = new Button(this);
            b.setText("推送给「" + name + "」 (" + ip + ":" + port + ")");
            b.setTextColor(Color.WHITE);
            b.setAllCaps(false);
            b.setTextSize(14);
            b.setBackground(Util.btnBg(Util.BLUE, this));
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Util.dp(this, 48));
            lp.setMargins(0, 0, 0, Util.dp(this, 10));
            root.addView(b, lp);
            b.setOnClickListener(new View.OnClickListener() {
                public void onClick(View v) {
                    castTo("http://" + ip + ":" + port, name);
                }
            });
        }
        setContentView(sv);
    }

    void castTo(final String base, final String tvName) {
        final String u = urlE.getText().toString().trim();
        if (!u.startsWith("http")) {
            Toast.makeText(this, "请填入 http 开头的视频网址", Toast.LENGTH_SHORT).show();
            return;
        }
        Util.prefs(this).edit().putString("last_cast", u).apply();
        status.setText("正在投屏到「" + tvName + "」…");
        new Thread(new Runnable() {
            public void run() {
                try {
                    Map<String, String> kv = new HashMap<String, String>();
                    kv.put("do", "push");
                    kv.put("url", u);
                    final String res = Util.postForm(base, kv, new long[1]);
                    runOnUiThread(new Runnable() {
                        public void run() {
                            status.setText("电视「" + tvName + "」返回：" + res);
                            Toast.makeText(CastActivity.this, "投屏指令已发送，请看电视", Toast.LENGTH_SHORT).show();
                        }
                    });
                } catch (final Exception e) {
                    runOnUiThread(new Runnable() {
                        public void run() {
                            status.setText("投屏失败：" + e.getMessage() + "（请确认电视猫影视处于打开状态并同 Wi-Fi）");
                        }
                    });
                }
            }
        }).start();
    }
}
