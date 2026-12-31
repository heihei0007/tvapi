package com.heihei.tvapi;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.DialogInterface;
import android.graphics.Color;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.AdapterView;
import android.widget.BaseAdapter;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class SpeedActivity extends Activity {
    static class Item {
        String name, url, info;
        long ms;
        boolean ok;
    }

    List<Item> items = new ArrayList<Item>();
    BaseAdapter adapter;
    TextView status;
    ExecutorService pool = Executors.newFixedThreadPool(12);
    volatile int runId = 0;

    public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.rgb(245, 247, 251));
        int pad = Util.dp(this, 10);
        root.setPadding(pad, pad, pad, pad);

        LinearLayout top = new LinearLayout(this);
        top.setOrientation(LinearLayout.HORIZONTAL);
        Button bSrc = makeBtn("测接口源（自建仓）", Util.BLUE);
        Button bLine = makeBtn("测镜像线路", Util.TEAL);
        LinearLayout.LayoutParams lp0 = new LinearLayout.LayoutParams(0, Util.dp(this, 42), 1f);
        top.addView(bSrc, lp0);
        LinearLayout.LayoutParams lp1 = new LinearLayout.LayoutParams(0, Util.dp(this, 42), 1f);
        lp1.setMargins(Util.dp(this, 8), 0, 0, 0);
        top.addView(bLine, lp1);
        root.addView(top);

        Button bUpd = new Button(this);
        bUpd.setText("检查 App 更新（当前 v" + Updater.localVersionName(this) + "）");
        bUpd.setTextSize(12.5f);
        bUpd.setSingleLine(true);
        bUpd.setTextColor(Util.BLUE);
        bUpd.setPadding(4, 0, 4, 0);
        bUpd.setBackground(Util.btnBg(Color.WHITE, this));
        LinearLayout.LayoutParams lpUpd = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Util.dp(this, 38));
        lpUpd.setMargins(0, Util.dp(this, 6), 0, 0);
        root.addView(bUpd, lpUpd);
        bUpd.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                Updater.check(SpeedActivity.this, true);
            }
        });

        status = new TextView(this);
        status.setTextSize(14);
        status.setTextColor(Util.DARK);
        status.setPadding(0, Util.dp(this, 10), 0, Util.dp(this, 8));
        status.setText("提示：数值为完整下载接口配置的最快耗时（测2次取快值）");
        root.addView(status);

        ListView lv = new ListView(this);
        lv.setDividerHeight(Util.dp(this, 1));
        adapter = new BaseAdapter() {
            public int getCount() { return items.size(); }
            public Object getItem(int p) { return items.get(p); }
            public long getItemId(int p) { return p; }
            public View getView(int p, View conv, ViewGroup parent) {
                LinearLayout row = new LinearLayout(SpeedActivity.this);
                row.setOrientation(LinearLayout.VERTICAL);
                row.setPadding(Util.dp(SpeedActivity.this, 8), Util.dp(SpeedActivity.this, 8), Util.dp(SpeedActivity.this, 8), Util.dp(SpeedActivity.this, 8));
                Item it = items.get(p);
                TextView t1 = new TextView(SpeedActivity.this);
                t1.setText((p + 1) + ". " + it.name);
                t1.setTextSize(15);
                t1.setTextColor(it.ok ? Util.DARK : Util.GRAY);
                t1.setTypeface(null, android.graphics.Typeface.BOLD);
                row.addView(t1);
                TextView t2 = new TextView(SpeedActivity.this);
                t2.setText(it.info);
                t2.setTextSize(12);
                t2.setTextColor(it.ok ? Util.TEAL : Util.GRAY);
                row.addView(t2);
                return row;
            }
        };
        lv.setAdapter(adapter);
        lv.setOnItemClickListener(new AdapterView.OnItemClickListener() {
            public void onItemClick(AdapterView<?> p, View v, int pos, long id) {
                final Item it = items.get(pos);
                if (!it.ok) {
                    Toast.makeText(SpeedActivity.this, "该线路暂不可用", Toast.LENGTH_SHORT).show();
                    return;
                }
                new AlertDialog.Builder(SpeedActivity.this)
                    .setTitle(it.name + " · " + it.ms + "ms")
                    .setItems(new String[]{"复制并拉起猫影视", "推送到电视换源", "复制地址到剪贴板"}, new DialogInterface.OnClickListener() {
                        public void onClick(DialogInterface d, int which) {
                            Util.setCurUrl(SpeedActivity.this, it.url);
                            if (which == 0) {
                                Util.launchSavedApp(SpeedActivity.this, false);
                            } else if (which == 1) {
                                startActivity(new android.content.Intent(SpeedActivity.this, PushActivity.class));
                            } else {
                                Util.copyText(SpeedActivity.this, it.url);
                                Toast.makeText(SpeedActivity.this, "已复制：" + it.url, Toast.LENGTH_SHORT).show();
                            }
                        }
                    }).setNegativeButton("关闭", null).show();
            }
        });
        root.addView(lv, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));
        setContentView(root);

        bSrc.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { startSourceSpeed(); }
        });
        bLine.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { startMirrorSpeed(); }
        });
        startSourceSpeed();
    }

    Button makeBtn(String t, int color) {
        Button b = new Button(this);
        b.setText(t);
        b.setTextColor(Color.WHITE);
        b.setTextSize(13);
        b.setAllCaps(false);
        b.setBackground(Util.btnBg(color, this));
        return b;
    }

    void startSourceSpeed() {
        final int myRun = ++runId;
        items.clear();
        adapter.notifyDataSetChanged();
        status.setText("正在读取源列表...");
        new Thread(new Runnable() {
            public void run() {
                try {
                    String listTxt = Util.httpGet(Util.REPO + "list.txt", 8000, 10000, 500000);
                    final List<Item> todo = new ArrayList<Item>();
                    for (String line : listTxt.split("\n")) {
                        String s = line.trim();
                        if (s.isEmpty() || s.startsWith("#")) continue;
                        String fn = s.split("\\|")[0].trim();
                        if (!fn.endsWith(".json")) continue;
                        Item it = new Item();
                        it.name = fn.substring(0, fn.length() - 5);
                        it.url = Util.TVBOX + Util.encodePath(fn);
                        todo.add(it);
                    }
                    runOnUiThread(new Runnable() {
                        public void run() { status.setText("共 " + todo.size() + " 个源，12 线程测速中..."); }
                    });
                    final int total = todo.size();
                    final int[] done = {0};
                    final List<Item> results = Collections.synchronizedList(new ArrayList<Item>());
                    for (final Item t : todo) {
                        pool.execute(new Runnable() {
                            public void run() {
                                long bestMs = Long.MAX_VALUE;
                                String bestInfo = "";
                                boolean ok = false;
                                for (int attempt = 0; attempt < 2; attempt++) {
                                    long t0 = System.currentTimeMillis();
                                    try {
                                        String body = Util.httpGet(t.url, 6000, 8000, 3000000);
                                        long dt = System.currentTimeMillis() - t0;
                                        JSONObject j = new JSONObject(body.trim());
                                        JSONArray sites = j.optJSONArray("sites");
                                        if (sites != null && sites.length() > 0) {
                                            ok = true;
                                            if (dt < bestMs) {
                                                bestMs = dt;
                                                int liveGroups = j.optJSONArray("lives") != null ? j.optJSONArray("lives").length() : 0;
                                                bestInfo = sites.length() + " 站" + (liveGroups > 0 ? " + " + liveGroups + " 直播组" : "（仅点播）") + " · " + dt + " ms";
                                            }
                                        } else {
                                            bestInfo = "无有效 sites 配置";
                                        }
                                    } catch (Exception e) {
                                        bestInfo = "连接失败/超时";
                                    }
                                }
                                t.ok = ok;
                                t.ms = ok ? bestMs : Long.MAX_VALUE;
                                t.info = ok ? (bestInfo + "  [点击选用]") : "❌ 不可用或超时";
                                results.add(t);
                                synchronized (done) { done[0]++; }
                                if (done[0] % 3 == 0 || done[0] == total) {
                                    runOnUiThread(new Runnable() {
                                        public void run() {
                                            if (myRun != runId) return;
                                            status.setText("测速中… 已完成 " + done[0] + "/" + total + "，测完自动按毫秒从快到慢排序");
                                        }
                                    });
                                }
                            }
                        });
                    }
                    // poll completion
                    while (true) {
                        synchronized (done) { if (done[0] >= total) break; }
                        Thread.sleep(300);
                    }
                    final List<Item> sorted = new ArrayList<Item>(results);
                    Collections.sort(sorted, new Comparator<Item>() {
                        public int compare(Item a, Item b) { return Long.compare(a.ms, b.ms); }
                    });
                    runOnUiThread(new Runnable() {
                        public void run() {
                            if (myRun != runId) return;
                            items.clear();
                            items.addAll(sorted);
                            adapter.notifyDataSetChanged();
                            int okc = 0;
                            for (Item x : items) if (x.ok) okc++;
                            String fastest = okc > 0 ? items.get(0).name + " (" + items.get(0).ms + "ms)" : "无";
                            status.setText("测完 " + total + " 个源，可用 " + okc + " 个！最快：" + fastest + "\n点击任意源可直接选用。");
                        }
                    });
                } catch (final Exception e) {
                    runOnUiThread(new Runnable() {
                        public void run() { status.setText("获取源列表失败：" + e.getMessage() + "（请检查网络后重进）"); }
                    });
                }
            }
        }).start();
    }

    void startMirrorSpeed() {
        final int myRun = ++runId;
        items.clear();
        adapter.notifyDataSetChanged();
        status.setText("正在测镜像线路...");
        new Thread(new Runnable() {
            public void run() {
                String cur = Util.getCurUrl(SpeedActivity.this);
                final String fn = cur.substring(cur.lastIndexOf('/') + 1);
                final String[][] bases = {
                    {"自建主站(我的GitHub)", Util.TVBOX},
                    {"分流线路", "https://0.wudaozhe.net/tvbox/"},
                    {"全球线路", "https://1.wudaozhe.net/tvbox/"},
                    {"备份三线", "https://0.12yue.de5.net/tvbox/"},
                    {"备份四线", "https://0.cdz.qzz.io/tvbox/"},
                    {"备份五线", "https://0.wdzb.eu.cc/tvbox/"}
                };
                final List<Item> results = Collections.synchronizedList(new ArrayList<Item>());
                final int[] done = {0};
                for (final String[] b : bases) {
                    pool.execute(new Runnable() {
                        public void run() {
                            long bestMs = Long.MAX_VALUE;
                            boolean ok = false;
                            String note = "不可用/超时";
                            for (int a = 0; a < 2; a++) {
                                long t0 = System.currentTimeMillis();
                                try {
                                    String body = Util.httpGet(b[1] + fn, 8000, 10000, 3000000);
                                    long dt = System.currentTimeMillis() - t0;
                                    if (body.trim().startsWith("{") && new JSONObject(body.trim()).optJSONArray("sites") != null) {
                                        ok = true;
                                        if (dt < bestMs) bestMs = dt;
                                    }
                                } catch (Exception e) {}
                            }
                            Item it = new Item();
                            it.name = b[0];
                            it.url = b[1] + fn;
                            it.ok = ok;
                            it.ms = ok ? bestMs : Long.MAX_VALUE;
                            it.info = ok ? (bestMs + " ms · [点击选用]") : "❌ 当前网络不可用";
                            results.add(it);
                            synchronized (done) { done[0]++; }
                        }
                    });
                }
                try {
                    while (true) {
                        synchronized (done) { if (done[0] >= bases.length) break; }
                        Thread.sleep(200);
                    }
                } catch (Exception e) {}
                final List<Item> sorted = new ArrayList<Item>(results);
                Collections.sort(sorted, new Comparator<Item>() {
                    public int compare(Item a, Item b) { return Long.compare(a.ms, b.ms); }
                });
                runOnUiThread(new Runnable() {
                    public void run() {
                        if (myRun != runId) return;
                        items.clear();
                        items.addAll(sorted);
                        adapter.notifyDataSetChanged();
                        status.setText("「" + fn + "」6 条镜像线路实测结果（按 ms 升序）：");
                    }
                });
            }
        }).start();
    }

    protected void onDestroy() {
        super.onDestroy();
        runId++;
        pool.shutdownNow();
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, android.content.Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        Updater.onActivityResult(this, requestCode);
    }
}
