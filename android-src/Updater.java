package com.heihei.tvapi;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.ViewGroup;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.MessageDigest;

public class Updater {
    static final String VER_JSON = "https://heihei0007.github.io/tvapi/version.json";
    static final int REQ_INSTALL_PERM = 7788;
    private static volatile boolean checking = false;
    private static final Handler UI = new Handler(Looper.getMainLooper());

    public static String localVersionName(Activity act) {
        try {
            return act.getPackageManager().getPackageInfo(act.getPackageName(), 0).versionName;
        } catch (Exception e) {
            return "?";
        }
    }

    private static int localVersionCode(Activity act) {
        try {
            PackageInfo pi = act.getPackageManager().getPackageInfo(act.getPackageName(), 0);
            return pi.versionCode;
        } catch (Exception e) {
            return 0;
        }
    }

    public static void check(final Activity act, final boolean manual) {
        if (checking) {
            if (manual) toast(act, "正在检查更新，请稍候…");
            return;
        }
        checking = true;
        if (manual) toast(act, "正在检查更新…");
        new Thread(new Runnable() {
            public void run() {
                HttpURLConnection con = null;
                try {
                    String u = VER_JSON + "?t=" + System.currentTimeMillis();
                    con = (HttpURLConnection) new URL(u).openConnection();
                    con.setConnectTimeout(10000);
                    con.setReadTimeout(10000);
                    con.setRequestProperty("Cache-Control", "no-cache");
                    con.setUseCaches(false);
                    if (con.getResponseCode() != 200) throw new Exception("服务器返回 HTTP " + con.getResponseCode());
                    String body = readString(con.getInputStream(), 65536);
                    JSONObject j = new JSONObject(body);
                    final int rCode = j.getInt("versionCode");
                    final String rName = j.optString("versionName", "");
                    final String rUrl = j.getString("url");
                    final String rNotes = j.optString("notes", "");
                    final String rSha = j.optString("sha256", "");
                    final int lCode = localVersionCode(act);
                    final String lName = localVersionName(act);
                    UI.post(new Runnable() {
                        public void run() {
                            checking = false;
                            if (rCode > lCode) {
                                new AlertDialog.Builder(act)
                                    .setTitle("发现新版本 v" + rName)
                                    .setMessage((TextUtils.isEmpty(rNotes) ? "" : rNotes + "\n\n") + "点「立即更新」将自动下载并安装。")
                                    .setPositiveButton("立即更新", new DialogInterface.OnClickListener() {
                                        public void onClick(DialogInterface d, int w) {
                                            downloadAndInstall(act, rUrl, rSha, rName);
                                        }
                                    })
                                    .setNegativeButton("稍后再说", null)
                                    .show();
                            } else if (manual) {
                                new AlertDialog.Builder(act)
                                    .setTitle("已是最新版本")
                                    .setMessage("当前版本：v" + lName + "\n无需更新。")
                                    .setPositiveButton("好的", null)
                                    .show();
                            }
                        }
                    });
                } catch (final Exception e) {
                    UI.post(new Runnable() {
                        public void run() {
                            checking = false;
                            if (manual) {
                                new AlertDialog.Builder(act)
                                    .setTitle("检查更新失败")
                                    .setMessage("原因：" + e.getMessage() + "\n请确认手机网络正常（能访问 GitHub Pages）。")
                                    .setPositiveButton("知道了", null)
                                    .show();
                            }
                        }
                    });
                } finally {
                    if (con != null) con.disconnect();
                }
            }
        }).start();
    }

    private static void downloadAndInstall(final Activity act, final String url, final String expectSha, final String versionName) {
        LinearLayout box = new LinearLayout(act);
        box.setOrientation(LinearLayout.VERTICAL);
        int p = Util.dp(act, 20);
        box.setPadding(p, Util.dp(act, 8), p, 0);
        final TextView tv = new TextView(act);
        tv.setTextSize(14);
        tv.setTextColor(Util.DARK);
        tv.setText("正在下载 v" + versionName + " …");
        final ProgressBar pb = new ProgressBar(act, null, android.R.attr.progressBarStyleHorizontal);
        pb.setMax(100);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Util.dp(act, 12));
        lp.setMargins(0, Util.dp(act, 12), 0, 0);
        box.addView(tv);
        box.addView(pb, lp);

        final AlertDialog dlg = new AlertDialog.Builder(act)
            .setTitle("下载安装包")
            .setView(box)
            .setCancelable(false)
            .create();
        dlg.show();

        new Thread(new Runnable() {
            public void run() {
                Exception lastErr = null;
                for (int attempt = 1; attempt <= 3; attempt++) {
                    try {
                        final File out = downloadOnce(act, url, expectSha, tv, pb);
                        UI.post(new Runnable() {
                            public void run() {
                                try { dlg.dismiss(); } catch (Exception e) {}
                                if (!act.isFinishing()) installNow(act, out);
                            }
                        });
                        return;
                    } catch (final Exception e) {
                        lastErr = e;
                        try { Thread.sleep(3000); } catch (InterruptedException ie) {}
                    }
                }
                final Exception fe = lastErr;
                UI.post(new Runnable() {
                    public void run() {
                        try { dlg.dismiss(); } catch (Exception e) {}
                        if (act.isFinishing()) return;
                        new AlertDialog.Builder(act)
                            .setTitle("下载更新失败")
                            .setMessage("原因：" + (fe == null ? "未知错误" : fe.getMessage()) + "\n可稍后重试，或用手机浏览器下载安装包。")
                            .setPositiveButton("好的", null)
                            .show();
                    }
                });
            }
        }).start();
    }

    private static File downloadOnce(final Activity act, final String url, final String expectSha, final TextView tv, final ProgressBar pb) throws Exception {
        HttpURLConnection con = null;
        File tmp = new File(act.getFilesDir(), "update_tmp.apk");
        File out = new File(act.getFilesDir(), "update.apk");
        try {
            String u = url + (url.contains("?") ? "&" : "?") + "t=" + System.currentTimeMillis();
            con = (HttpURLConnection) new URL(u).openConnection();
            con.setInstanceFollowRedirects(true);
            con.setConnectTimeout(15000);
            con.setReadTimeout(20000);
            con.setRequestProperty("Cache-Control", "no-cache");
            con.setUseCaches(false);
            if (con.getResponseCode() != 200) throw new Exception("下载返回 HTTP " + con.getResponseCode());
            final int total = con.getContentLength();
            InputStream in = con.getInputStream();
            FileOutputStream fos = new FileOutputStream(tmp);
            byte[] buf = new byte[16384];
            int n;
            long read = 0;
            while ((n = in.read(buf)) != -1) {
                fos.write(buf, 0, n);
                read += n;
                if (total > 0) {
                    final int pct = (int) (read * 100L / total);
                    UI.post(new Runnable() {
                        public void run() {
                            try {
                                pb.setProgress(pct);
                                tv.setText("正在下载安装包… " + pct + "%");
                            } catch (Exception e) {}
                        }
                    });
                }
            }
            fos.flush();
            fos.close();
            in.close();

            if (tmp.length() < 10000) throw new Exception("下载文件过小，可能不完整");
            FileInputStream fis = new FileInputStream(tmp);
            byte[] head = new byte[2];
            int r1 = fis.read(head);
            fis.close();
            if (r1 < 2 || head[0] != 'P' || head[1] != 'K') throw new Exception("下载内容不是有效安装包（可能是缓存旧页）");

            if (!TextUtils.isEmpty(expectSha)) {
                String actual = sha256(tmp);
                if (!actual.equalsIgnoreCase(expectSha)) {
                    throw new Exception("文件哈希校验不一致，稍后自动重试");
                }
            }
            if (out.exists()) out.delete();
            if (!tmp.renameTo(out)) {
                throw new Exception("重命名安装包失败");
            }
            return out;
        } finally {
            if (con != null) con.disconnect();
        }
    }

    private static String sha256(File f) throws Exception {
        MessageDigest md = MessageDigest.getInstance("SHA-256");
        FileInputStream in = new FileInputStream(f);
        byte[] b = new byte[16384];
        int n;
        while ((n = in.read(b)) != -1) md.update(b, 0, n);
        in.close();
        byte[] d = md.digest();
        StringBuilder sb = new StringBuilder();
        for (byte x : d) sb.append(String.format("%02x", x));
        return sb.toString();
    }

    public static void installNow(final Activity act, File apk) {
        if (Looper.myLooper() != Looper.getMainLooper()) {
            final File fArg = apk;
            UI.post(new Runnable() { public void run() { installNow(act, fArg); } });
            return;
        }
        if (!apk.exists()) {
            toast(act, "安装包不存在，请重新检查更新");
            return;
        }
        if (Build.VERSION.SDK_INT >= 26 && !act.getPackageManager().canRequestPackageInstalls()) {
            act.getSharedPreferences("prefs", 0).edit().putString("pending_apk", apk.getAbsolutePath()).apply();
            new AlertDialog.Builder(act)
                .setTitle("需允许本 App 安装应用")
                .setMessage("首次在 App 内自动更新，系统要求先授权「允许安装未知应用」。\n\n点「去开启」后在设置页打开允许开关，再按手机「返回」键，会自动继续安装。")
                .setPositiveButton("去开启", new DialogInterface.OnClickListener() {
                    public void onClick(DialogInterface d, int w) {
                        try {
                            Intent i = new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + act.getPackageName()));
                            act.startActivityForResult(i, REQ_INSTALL_PERM);
                        } catch (Exception e) {
                            toast(act, "无法打开设置页：" + e.getMessage());
                        }
                    }
                })
                .setNegativeButton("取消", null)
                .show();
            return;
        }
        doInstall(act, apk);
    }

    private static void doInstall(Activity act, File apk) {
        Uri uri = Uri.parse("content://com.heihei.tvapi.apkprovider/update.apk");
        try {
            Intent i = new Intent(Intent.ACTION_VIEW);
            i.setDataAndType(uri, "application/vnd.android.package-archive");
            i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            act.startActivity(i);
            act.getSharedPreferences("prefs", 0).edit().remove("pending_apk").apply();
        } catch (Exception e) {
            try {
                Intent i2 = new Intent(Intent.ACTION_INSTALL_PACKAGE, uri);
                i2.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                i2.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                act.startActivity(i2);
            } catch (Exception e2) {
                toast(act, "无法打开安装器：" + e2.getMessage());
            }
        }
    }

    public static boolean onActivityResult(Activity act, int requestCode) {
        if (requestCode != REQ_INSTALL_PERM) return false;
        String path = act.getSharedPreferences("prefs", 0).getString("pending_apk", "");
        if (TextUtils.isEmpty(path)) return false;
        File f = new File(path);
        if (Build.VERSION.SDK_INT >= 26 && !act.getPackageManager().canRequestPackageInstalls()) {
            toast(act, "尚未开启「允许安装应用」权限，已暂停自动安装");
            return true;
        }
        if (f.exists()) {
            toast(act, "权限已获取，继续安装…");
            doInstall(act, f);
        }
        return true;
    }

    private static String readString(InputStream in, int maxLen) throws Exception {
        byte[] b = new byte[8192];
        int n;
        java.io.ByteArrayOutputStream bos = new java.io.ByteArrayOutputStream();
        while ((n = in.read(b)) != -1) {
            bos.write(b, 0, n);
            if (bos.size() > maxLen) break;
        }
        in.close();
        return bos.toString("UTF-8");
    }

    private static void toast(final Activity act, final String s) {
        if (Looper.myLooper() == Looper.getMainLooper()) {
            Toast.makeText(act, s, Toast.LENGTH_SHORT).show();
        } else {
            UI.post(new Runnable() {
                public void run() { Toast.makeText(act, s, Toast.LENGTH_SHORT).show(); }
            });
        }
    }
}
