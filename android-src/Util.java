package com.heihei.tvapi;

import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.TextView;
import android.widget.BaseAdapter;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.os.Build;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.StateListDrawable;
import android.util.TypedValue;
import android.widget.Toast;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLDecoder;
import java.net.URLEncoder;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

public class Util {
    public static final String REPO = "https://heihei0007.github.io/tvapi/";
    public static final String TVBOX = REPO + "tvbox/";
    public static final int BLUE = Color.rgb(37, 99, 235);
    public static final int TEAL = Color.rgb(13, 148, 136);
    public static final int DARK = Color.rgb(15, 23, 42);
    public static final int GRAY = Color.rgb(100, 116, 139);

    public static int dp(Context c, float v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, c.getResources().getDisplayMetrics());
    }

    public static GradientDrawable round(int color, Context c, float radiusDp) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(color);
        g.setCornerRadius(dp(c, radiusDp));
        return g;
    }

    public static StateListDrawable btnBg(int color, Context c) {
        GradientDrawable normal = round(color, c, 8);
        GradientDrawable pressed = round(darken(color), c, 8);
        StateListDrawable s = new StateListDrawable();
        s.addState(new int[]{android.R.attr.state_pressed}, pressed);
        s.addState(new int[]{}, normal);
        return s;
    }

    static int darken(int color) {
        return Color.rgb(Math.max(0, (int)(Color.red(color) * 0.85)), Math.max(0, (int)(Color.green(color) * 0.85)), Math.max(0, (int)(Color.blue(color) * 0.85)));
    }

    public static SharedPreferences prefs(Context c) {
        return c.getSharedPreferences("tvapi_prefs", Context.MODE_PRIVATE);
    }

    public static String getCurUrl(Context c) {
        return prefs(c).getString("last_src", TVBOX + "饭太硬.json");
    }

    public static void setCurUrl(Context c, String u) {
        prefs(c).edit().putString("last_src", u).apply();
    }

    public static String encodePath(String s) {
        try { return URLEncoder.encode(s, "UTF-8").replace("+", "%20"); } catch (Exception e) { return s; }
    }

    public static String shortNameFromUrl(String u) {
        try {
            String last = u.substring(u.lastIndexOf('/') + 1);
            last = URLDecoder.decode(last, "UTF-8");
            if (last.endsWith(".json")) last = last.substring(0, last.length() - 5);
            return last;
        } catch (Exception e) { return "自定义源"; }
    }

    public static String httpGet(String urlStr, int connMs, int readMs, int maxBytes) throws Exception {
        HttpURLConnection conn = (HttpURLConnection) new URL(urlStr).openConnection();
        try {
            conn.setConnectTimeout(connMs);
            conn.setReadTimeout(readMs);
            conn.setInstanceFollowRedirects(true);
            conn.setRequestProperty("Connection", "close");
            conn.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36 Chrome/120 Mobile");
            int code = conn.getResponseCode();
            if (code < 200 || code >= 300) throw new Exception("HTTP " + code);
            InputStream in = conn.getInputStream();
            ByteArrayOutputStream bos = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n, total = 0;
            while ((n = in.read(buf)) != -1) {
                bos.write(buf, 0, n);
                total += n;
                if (maxBytes > 0 && total >= maxBytes) break;
            }
            in.close();
            return new String(bos.toByteArray(), "UTF-8");
        } finally {
            conn.disconnect();
        }
    }

    public static String postForm(String baseHttp, Map<String, String> kv, long[] elapsed) throws Exception {
        StringBuilder sb = new StringBuilder();
        for (Map.Entry<String, String> e : kv.entrySet()) {
            if (sb.length() > 0) sb.append('&');
            sb.append(URLEncoder.encode(e.getKey(), "UTF-8")).append('=').append(URLEncoder.encode(e.getValue(), "UTF-8"));
        }
        byte[] body = sb.toString().getBytes("UTF-8");
        long t0 = System.currentTimeMillis();
        HttpURLConnection conn = (HttpURLConnection) new URL(baseHttp + "/action").openConnection();
        try {
            conn.setRequestMethod("POST");
            conn.setDoOutput(true);
            conn.setConnectTimeout(4000);
            conn.setReadTimeout(8000);
            conn.setRequestProperty("Content-Type", "application/x-www-form-urlencoded; charset=UTF-8");
            conn.setRequestProperty("Connection", "close");
            OutputStream os = conn.getOutputStream();
            os.write(body);
            os.flush();
            os.close();
            int code = conn.getResponseCode();
            InputStream in = code >= 400 ? conn.getErrorStream() : conn.getInputStream();
            String resp = "";
            if (in != null) {
                ByteArrayOutputStream bos = new ByteArrayOutputStream();
                byte[] buf = new byte[4096];
                int n;
                while ((n = in.read(buf)) != -1 && bos.size() < 8192) bos.write(buf, 0, n);
                resp = new String(bos.toByteArray(), "UTF-8");
                in.close();
            }
            if (elapsed != null) elapsed[0] = System.currentTimeMillis() - t0;
            return "HTTP " + code + (resp.trim().length() > 0 && resp.trim().length() < 120 ? " · " + resp.trim() : "");
        } finally {
            conn.disconnect();
        }
    }

    public static void copyText(Context c, String text) {
        ClipboardManager cm = (ClipboardManager) c.getSystemService(Context.CLIPBOARD_SERVICE);
        cm.setPrimaryClip(ClipData.newPlainText("TV源地址", text));
    }

    public static String tvDefaultName(int i) {
        return new String[]{"客厅电视", "主卧电视", "次卧电视"}[i];
    }

    public static String tvDefaultIp(int i) {
        return new String[]{"192.168.88.8", "192.168.88.35", "192.168.88.46"}[i];
    }


    public static void applyBars(Activity act, int bgColor, int navColor) {
        try {
            act.getWindow().setStatusBarColor(bgColor);
            if (Build.VERSION.SDK_INT >= 23) {
                act.getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR);
            }
            act.getWindow().setNavigationBarColor(navColor);
        } catch (Exception e) {}
    }

    public static Button blueBtn(Context c, String text) {
        Button b = new Button(c);
        b.setText(text);
        b.setTextColor(Color.WHITE);
        b.setAllCaps(false);
        b.setSingleLine(true);
        b.setGravity(android.view.Gravity.CENTER);
        b.setPadding(4, 0, 4, 0);
        b.setMinWidth(0);
        b.setMinimumWidth(0);
        b.setBackground(btnBg(BLUE, c));
        return b;
    }

    public static void launchSavedApp(final Activity act, boolean forcePick) {
        final String url = getCurUrl(act);
        copyText(act, url);
        final PackageManager pm = act.getPackageManager();
        final SharedPreferences sp = prefs(act);
        String savedPkg = sp.getString("saved_pkg", "");
        String savedLabel = sp.getString("saved_label", "猫影视");
        if (!forcePick && savedPkg.length() > 0) {
            Intent it = pm.getLaunchIntentForPackage(savedPkg);
            if (it != null) {
                try {
                    act.startActivity(it);
                    Toast.makeText(act, "已复制源地址！打开" + savedLabel + "后到配置框长按粘贴即可", Toast.LENGTH_LONG).show();
                    return;
                } catch (Exception e) {}
            }
        }
        List<ApplicationInfo> apps = pm.getInstalledApplications(0);
        final List<String> pkgs = new ArrayList<String>();
        final List<String> labels = new ArrayList<String>();
        for (ApplicationInfo ai : apps) {
            if (ai.packageName.equals(act.getPackageName())) continue;
            if (pm.getLaunchIntentForPackage(ai.packageName) == null) continue;
            String label = String.valueOf(pm.getApplicationLabel(ai));
            pkgs.add(ai.packageName);
            labels.add(label);
        }
        List<Integer> order = new ArrayList<Integer>();
        for (int i = 0; i < pkgs.size(); i++) order.add(i);
        Collections.sort(order, new Comparator<Integer>() {
            public int compare(Integer a, Integer b) {
                int ra = rank(labels.get(a)), rb = rank(labels.get(b));
                if (ra != rb) return ra - rb;
                return labels.get(a).compareToIgnoreCase(labels.get(b));
            }
        });
        final List<String> fPkgs = new ArrayList<String>();
        final List<String> fLabels = new ArrayList<String>();
        for (Integer idx : order) {
            fPkgs.add(pkgs.get(idx));
            fLabels.add(labels.get(idx));
        }
        fPkgs.add("");
        fLabels.add("仅复制地址，不打开应用");

        final LinearLayout card = new LinearLayout(act);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setBackgroundColor(Color.WHITE);
        card.setPadding(dp(act, 16), dp(act, 12), dp(act, 16), dp(act, 14));

        TextView t = new TextView(act);
        t.setText("选择要拉起的影视 App");
        t.setTextSize(16.5f);
        t.setTextColor(DARK);
        t.setGravity(android.view.Gravity.CENTER);
        t.setTypeface(null, android.graphics.Typeface.BOLD);
        card.addView(t);

        TextView sub = new TextView(act);
        sub.setText("选一次自动记住；已自动复制当前源地址到剪贴板");
        sub.setTextSize(11.5f);
        sub.setTextColor(GRAY);
        sub.setGravity(android.view.Gravity.CENTER);
        LinearLayout.LayoutParams sublp = new LinearLayout.LayoutParams(-1, -2);
        sublp.setMargins(0, dp(act, 4), 0, dp(act, 8));
        card.addView(sub, sublp);

        final ListView lv = new ListView(act);
        lv.setDivider(new android.graphics.drawable.ColorDrawable(Color.rgb(226, 232, 240)));
        lv.setDividerHeight(Util.dp(act, 1));
        BaseAdapter adp = new BaseAdapter() {
            public int getCount() { return fLabels.size(); }
            public Object getItem(int pos) { return fLabels.get(pos); }
            public long getItemId(int pos) { return pos; }
            public View getView(int pos, View cv, ViewGroup parent) {
                TextView tv = new TextView(act);
                String txt = fLabels.get(pos);
                boolean highlight = txt.toLowerCase().contains("cattv") || txt.contains("猫影视");
                tv.setText(txt + (pIsSaved(pkgsSaved(sp), fPkgs.get(pos)) ? "  (已绑定)" : ""));
                tv.setTextSize(14);
                tv.setTextColor(highlight ? BLUE : DARK);
                tv.setTypeface(null, highlight ? android.graphics.Typeface.BOLD : android.graphics.Typeface.NORMAL);
                int pv = dp(act, 12);
                tv.setPadding(dp(act, 8), pv, dp(act, 8), pv);
                return tv;
            }
        };
        lv.setAdapter(adp);
        LinearLayout.LayoutParams lvlp = new LinearLayout.LayoutParams(-1, dp(act, 300));
        lvlp.setMargins(0, 0, 0, dp(act, 10));
        card.addView(lv, lvlp);

        Button bCancel = blueBtn(act, "取消");
        bCancel.setBackground(btnBg(Color.rgb(148, 163, 184), act));
        card.addView(bCancel, new LinearLayout.LayoutParams(-1, dp(act, 42)));

        final AlertDialog dlg = new AlertDialog.Builder(act).setView(card).create();
        lv.setOnItemClickListener(new android.widget.AdapterView.OnItemClickListener() {
            public void onItemClick(android.widget.AdapterView<?> parent, View view, int which, long id) {
                dlg.dismiss();
                String p = fPkgs.get(which);
                if (p.length() == 0) {
                    Toast.makeText(act, "已复制源地址到剪贴板", Toast.LENGTH_SHORT).show();
                    return;
                }
                String label = fLabels.get(which);
                sp.edit().putString("saved_pkg", p).putString("saved_label", label).apply();
                Intent it = pm.getLaunchIntentForPackage(p);
                if (it != null) {
                    try {
                        act.startActivity(it);
                        Toast.makeText(act, "已复制源地址！打开" + label + "后长按输入框粘贴即可", Toast.LENGTH_LONG).show();
                    } catch (Exception e) {
                        Toast.makeText(act, "拉起失败：" + e.getMessage(), Toast.LENGTH_SHORT).show();
                    }
                }
            }
        });
        bCancel.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { dlg.dismiss(); }
        });
        dlg.show();
        try { dlg.getWindow().setBackgroundDrawable(Util.round(Color.WHITE, act, 16)); } catch (Exception e) {}
    }

    private static String pkgsSaved(SharedPreferences sp) { return sp.getString("saved_pkg", ""); }
    private static boolean pIsSaved(String a, String b) { return a != null && a.equals(b); }

    static int rank(String label) {
        String l = label.toLowerCase();
        if (l.contains("cattv") || l.contains("猫影视")) return 0;
        if (l.contains("猫")) return 1;
        if (l.contains("影视") || l.contains("tvbox") || l.contains("ok影视")) return 2;
        return 3;
    }
}
