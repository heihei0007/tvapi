package com.heihei.tvapi;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.DialogInterface;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.net.wifi.WifiManager;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class PushActivity extends Activity {
    EditText urlEdit, nameEdit;
    EditText[] nameE = new EditText[3];
    EditText[] ipE = new EditText[3];
    EditText[] portE = new EditText[3];
    TextView[] stTv = new TextView[3];
    ExecutorService pool = Executors.newFixedThreadPool(24);

    public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        Util.applyBars(this, Color.rgb(245, 247, 251), Color.rgb(245, 247, 251));
        final SharedPreferences sp = Util.prefs(this);
        ScrollView sv = new ScrollView(this);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.rgb(245, 247, 251));
        int pad = Util.dp(this, 12);
        root.setPadding(pad, Util.dp(this, 6), pad, pad);
        sv.addView(root);

        // source card
        LinearLayout srcCard = card();
        srcCard.addView(label("当前要推送的源（支持 .json 配置或猫源 .js.md5 地址，可改）："));
        urlEdit = new EditText(this);
        urlEdit.setSingleLine(true);
        urlEdit.setTextSize(13);
        urlEdit.setText(Util.getCurUrl(this));
        srcCard.addView(urlEdit, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Util.dp(this, 44)));

        LinearLayout nrow = new LinearLayout(this);
        nrow.addView(label("源名称："));
        nameEdit = new EditText(this);
        nameEdit.setSingleLine(true);
        nameEdit.setText(Util.shortNameFromUrl(urlEdit.getText().toString()));
        nrow.addView(nameEdit, new LinearLayout.LayoutParams(0, Util.dp(this, 44), 1f));
        srcCard.addView(nrow);

        LinearLayout presets = new LinearLayout(this);
        String[] ps = {"饭太硬", "肥猫", "摸鱼", "王二小", "潇洒"};
        for (final String p : ps) {
            Button b = new Button(this);
            b.setText(p);
            b.setTextSize(12);
            b.setAllCaps(false);
            b.setBackground(Util.btnBg(Color.rgb(226, 232, 240), this));
            b.setTextColor(Util.DARK);
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, Util.dp(this, 38), 1f);
            lp.setMargins(2, Util.dp(this, 6), 2, 0);
            presets.addView(b, lp);
            b.setOnClickListener(new View.OnClickListener() {
                public void onClick(View v) {
                    urlEdit.setText(Util.TVBOX + Util.encodePath(p + ".json"));
                    nameEdit.setText(p);
                }
            });
        }
        srcCard.addView(presets);
        root.addView(srcCard);

        // auto search button
        Button searchBtn = new Button(this);
        searchBtn.setText("🔍 自动搜索家里的猫影视（识别 CatTV·接口）");
        searchBtn.setTextColor(Color.WHITE);
        searchBtn.setAllCaps(false);
        searchBtn.setBackground(Util.btnBg(Util.BLUE, this));
        root.addView(searchBtn, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Util.dp(this, 46)));
        root.addView(gap(8));

        // TV cards
        for (int i = 0; i < 3; i++) {
            final int idx = i;
            LinearLayout c = card();
            nameE[i] = new EditText(this);
            nameE[i].setSingleLine(true);
            nameE[i].setText(sp.getString("tv_name_" + i, Util.tvDefaultName(i)));
            nameE[i].setHint("电视名称");
            c.addView(nameE[i], new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Util.dp(this, 42)));

            LinearLayout ipline = new LinearLayout(this);
            ipE[i] = new EditText(this);
            ipE[i].setSingleLine(true);
            ipE[i].setText(sp.getString("tv_ip_" + i, Util.tvDefaultIp(i)));
            ipE[i].setHint("IP 地址");
            ipline.addView(ipE[i], new LinearLayout.LayoutParams(0, Util.dp(this, 42), 3f));
            portE[i] = new EditText(this);
            portE[i].setSingleLine(true);
            portE[i].setInputType(InputType.TYPE_CLASS_NUMBER);
            portE[i].setText(sp.getString("tv_port_" + i, "9978"));
            portE[i].setHint("端口");
            LinearLayout.LayoutParams plp = new LinearLayout.LayoutParams(0, Util.dp(this, 42), 1f);
            plp.setMargins(Util.dp(this, 6), 0, 0, 0);
            ipline.addView(portE[i], plp);
            c.addView(ipline);

            stTv[i] = new TextView(this);
            stTv[i].setTextSize(12);
            stTv[i].setTextColor(Util.GRAY);
            stTv[i].setText("提示：推送前请让电视猫影视处于前台并打开「当前接口配置」弹窗");
            stTv[i].setPadding(0, Util.dp(this, 4), 0, Util.dp(this, 4));
            c.addView(stTv[i]);

            LinearLayout brow = new LinearLayout(this);
            Button chk = new Button(this);
            chk.setText("检测连接");
            chk.setTextSize(13);
            chk.setAllCaps(false);
            chk.setBackground(Util.btnBg(Color.rgb(100, 116, 139), this));
            chk.setTextColor(Color.WHITE);
            brow.addView(chk, new LinearLayout.LayoutParams(0, Util.dp(this, 44), 1f));

            Button push = new Button(this);
            push.setText("📺 推送源到这台");
            push.setTextSize(13);
            push.setAllCaps(false);
            push.setBackground(Util.btnBg(Util.BLUE, this));
            push.setTextColor(Color.WHITE);
            LinearLayout.LayoutParams plp2 = new LinearLayout.LayoutParams(0, Util.dp(this, 44), 2f);
            plp2.setMargins(Util.dp(this, 8), 0, 0, 0);
            brow.addView(push, plp2);
            c.addView(brow);

            root.addView(c);
            root.addView(gap(8));

            chk.setOnClickListener(new View.OnClickListener() {
                public void onClick(View v) {
                    saveSlot(idx);
                    checkTv(idx);
                }
            });
            push.setOnClickListener(new View.OnClickListener() {
                public void onClick(View v) {
                    saveSlot(idx);
                    pushTo(idx);
                }
            });
        }

        TextView tip = new TextView(this);
        tip.setTextSize(12);
        tip.setTextColor(Util.GRAY);
        tip.setText("推送原理：向 http://电视IP:端口/action 提交 do=setting、text=接口网址、name=名称（与猫影视官方网页脚本完全一致）。若提示连不上，请检查手机与电视是否同一 Wi-Fi，并在电视上打开猫影视的「当前接口配置」页面后再试。");
        tip.setPadding(0, Util.dp(this, 6), 0, Util.dp(this, 20));
        root.addView(tip);

        setContentView(sv);
        searchBtn.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { autoSearch(); }
        });
    }

    LinearLayout card() {
        LinearLayout c = new LinearLayout(this);
        c.setOrientation(LinearLayout.VERTICAL);
        c.setBackground(Util.round(Color.WHITE, this, 10));
        c.setPadding(Util.dp(this, 10), Util.dp(this, 10), Util.dp(this, 10), Util.dp(this, 10));
        return c;
    }

    View gap(int dp) {
        View v = new View(this);
        v.setLayoutParams(new LinearLayout.LayoutParams(1, Util.dp(this, dp)));
        return v;
    }

    TextView label(String s) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(12);
        t.setTextColor(Util.DARK);
        return t;
    }

    void saveSlot(int i) {
        Util.prefs(this).edit()
            .putString("tv_name_" + i, nameE[i].getText().toString().trim())
            .putString("tv_ip_" + i, ipE[i].getText().toString().trim())
            .putString("tv_port_" + i, portE[i].getText().toString().trim())
            .apply();
    }

    String baseOf(int i) {
        return "http://" + ipE[i].getText().toString().trim() + ":" + portE[i].getText().toString().trim();
    }

    void checkTv(final int i) {
        final String url = baseOf(i) + "/";
        stTv[i].setText("正在检测…");
        stTv[i].setTextColor(Util.GRAY);
        new Thread(new Runnable() {
            public void run() {
                long t0 = System.currentTimeMillis();
                try {
                    String body = Util.httpGet(url, 3000, 4000, 32768);
                    long dt = System.currentTimeMillis() - t0;
                    final boolean isCat = body.contains("CatTV") || body.contains("接口");
                    runOnUiThread(new Runnable() {
                        public void run() {
                            if (isCat) {
                                stTv[i].setText("✅ 猫影视服务在线（端口已确认）");
                                stTv[i].setTextColor(Util.TEAL);
                            } else {
                                stTv[i].setText("⚠️ 端口通了，但不是猫影视页面");
                                stTv[i].setTextColor(Color.rgb(217, 119, 6));
                            }
                        }
                    });
                } catch (final Exception e) {
                    runOnUiThread(new Runnable() {
                        public void run() {
                            stTv[i].setText("❌ 未连上：" + e.getClass().getSimpleName() + "（请确认电视猫影视配置弹窗已打开）");
                            stTv[i].setTextColor(Color.rgb(220, 38, 38));
                        }
                    });
                }
            }
        }).start();
    }

    void pushTo(final int i) {
        final String base = baseOf(i);
        final String srcUrl = urlEdit.getText().toString().trim();
        final String srcName = nameEdit.getText().toString().trim().length() > 0 ? nameEdit.getText().toString().trim() : Util.shortNameFromUrl(srcUrl);
        Util.setCurUrl(this, srcUrl);
        stTv[i].setText("正在推送源到「" + nameE[i].getText().toString() + "」…");
        stTv[i].setTextColor(Util.BLUE);
        new Thread(new Runnable() {
            public void run() {
                long[] ms = {0};
                try {
                    Map<String, String> kv = new HashMap<String, String>();
                    kv.put("do", "setting");
                    kv.put("text", srcUrl);
                    kv.put("name", srcName);
                    String res = Util.postForm(base, kv, ms);
                    final String r = res;
                    runOnUiThread(new Runnable() {
                        public void run() {
                            if (r.contains("HTTP 200")) {
                                stTv[i].setText("✅ 已推送「" + srcName + "」！请看电视屏幕是否已刷新源（" + ms[0] + "ms）");
                                stTv[i].setTextColor(Util.TEAL);
                                Toast.makeText(PushActivity.this, "推送指令已送达，请看一眼电视", Toast.LENGTH_LONG).show();
                            } else {
                                stTv[i].setText("⚠️ 电视返回：" + r);
                                stTv[i].setTextColor(Color.rgb(217, 119, 6));
                            }
                        }
                    });
                } catch (final Exception e) {
                    runOnUiThread(new Runnable() {
                        public void run() {
                            stTv[i].setText("❌ 推送失败：" + e.getMessage() + "（请确认电视打开「当前接口配置」页面且同 Wi-Fi）");
                            stTv[i].setTextColor(Color.rgb(220, 38, 38));
                        }
                    });
                }
            }
        }).start();
    }

    void autoSearch() {
        Toast.makeText(this, "正在扫描家中局域网里的猫影视服务（约 5～10 秒）…", Toast.LENGTH_LONG).show();
        new Thread(new Runnable() {
            public void run() {
                String prefix = "192.168.88.";
                String ip0 = ipE[0].getText().toString().trim();
                int lastDot = ip0.lastIndexOf('.');
                if (lastDot > 0) prefix = ip0.substring(0, lastDot + 1);
                try {
                    WifiManager wm = (WifiManager) getApplicationContext().getSystemService(Context.WIFI_SERVICE);
                    if (wm != null) {
                        int wi = wm.getConnectionInfo().getIpAddress();
                        if (wi != 0) {
                            String wip = (wi & 0xff) + "." + ((wi >> 8) & 0xff) + "." + ((wi >> 16) & 0xff) + ".";
                            if (wip.startsWith("192.168.") || wip.startsWith("10.")) prefix = wip;
                        }
                    }
                } catch (Exception e) {}

                final List<String> found = Collections.synchronizedList(new ArrayList<String>());
                List<Thread> ths = new ArrayList<Thread>();
                final String fp = prefix;
                ExecutorService sc = Executors.newFixedThreadPool(32);
                for (int h = 1; h <= 254; h++) {
                    final String host = fp + h;
                    sc.execute(new Runnable() {
                        public void run() {
                            try {
                                String body = Util.httpGet("http://" + host + ":9978/", 700, 1200, 20000);
                                if (body.contains("CatTV") && (body.contains("接口") || body.contains("setting_text"))) {
                                    found.add(host + ":9978");
                                }
                            } catch (Exception e) {}
                        }
                    });
                }
                sc.shutdown();
                try {
                    while (!sc.isTerminated()) Thread.sleep(200);
                } catch (Exception e) {}

                Collections.sort(found);
                runOnUiThread(new Runnable() {
                    public void run() { handleSearchResult(new ArrayList<String>(found)); }
                });
            }
        }).start();
    }

    void handleSearchResult(final List<String> found) {
        // auto-match by IP to existing slots
        int matched = 0;
        for (String f : found) {
            final String fip = f.split(":")[0];
            for (int i = 0; i < 3; i++) {
                if (ipE[i].getText().toString().trim().equals(fip)) {
                    portE[i].setText("9978");
                    saveSlot(i);
                    stTv[i].setText("✅ 自动搜索确认在线（" + f + "）");
                    stTv[i].setTextColor(Util.TEAL);
                    matched++;
                }
            }
        }
        if (found.size() == 0) {
            new AlertDialog.Builder(this)
                .setTitle("未搜到在线的猫影视服务")
                .setMessage("在 " + (found.size() == 0 ? "" : "") + "当前 Wi-Fi 网段扫描 9978 端口没找到 CatTV 页面。\n\n请确认：1) 手机连的是家里 Wi-Fi；2) 电视猫影视已打开并停留在「当前接口配置」弹窗页面。")
                .setPositiveButton("知道了", null).show();
            return;
        }
        if (matched == found.size()) {
            Toast.makeText(this, "自动搜索完成：搜到 " + found.size() + " 台猫影视，已全部对应到电视卡片！", Toast.LENGTH_LONG).show();
            return;
        }
        // some found IPs are not in cards -> let user bind
        new AlertDialog.Builder(this)
            .setTitle("找到 " + found.size() + " 台猫影视，部分未在卡片中")
            .setItems(found.toArray(new String[0]), new DialogInterface.OnClickListener() {
                public void onClick(DialogInterface d, int which) {
                    final String f = found.get(which);
                    final String partsIp = f.split(":")[0];
                    final String partsPort = f.split(":")[1];
                    new AlertDialog.Builder(PushActivity.this)
                        .setTitle("把 " + f + " 填入哪张电视卡片？")
                        .setItems(new String[]{nameE[0].getText().toString(), nameE[1].getText().toString(), nameE[2].getText().toString()}, new DialogInterface.OnClickListener() {
                            public void onClick(DialogInterface d2, int slot) {
                                ipE[slot].setText(partsIp);
                                portE[slot].setText(partsPort);
                                saveSlot(slot);
                                stTv[slot].setText("✅ 已通过自动搜索更新为 " + f);
                                stTv[slot].setTextColor(Util.TEAL);
                            }
                        }).show();
                }
            }).setNegativeButton("关闭", null).show();
    }

    protected void onDestroy() {
        super.onDestroy();
        pool.shutdownNow();
    }
}
