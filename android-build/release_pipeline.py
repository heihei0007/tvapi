#!/usr/bin/env python3
"""自动打包 + 自动发 Release + 更新 version.json / 仓库根目录安装包并提交（全程使用临时目录存密钥）。"""
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

import build_apk

REPO = Path(__file__).resolve().parent.parent


def run(cmd, env=None):
    print("+", " ".join(str(c) for c in cmd)[:180], flush=True)
    subprocess.run([str(c) for c in cmd], cwd=REPO, env=env, check=True)


def out(cmd, env=None):
    return subprocess.check_output([str(c) for c in cmd], cwd=REPO, env=env, text=True).strip()


def bump_patch(vname: str) -> str:
    parts = vname.split(".")
    while len(parts) < 3:
        parts.append("0")
    parts[-1] = str(int(parts[-1]) + 1)
    return ".".join(parts)


def main():
    vinfo = json.loads((REPO / "version.json").read_text(encoding="utf-8"))
    cur_vc = int(vinfo["versionCode"])
    cur_vn = str(vinfo["versionName"])

    req_vn = os.environ.get("INPUT_VERSION_NAME", "").strip()
    vn = req_vn if req_vn else bump_patch(cur_vn)
    vc = cur_vc + 1

    # 若指定版本号与当前相同且 tag 已存在，则自动递增 versionCode 避免版本倒退
    notes = os.environ.get("INPUT_NOTES", "").strip() or f"1. 云端自动打包发布 v{vn}（版本号 {vc}，签名与原包一致）；\n2. 可在 GitHub Releases 页下载安装包。"

    tag = f"v{vn}"
    # 检查远端 tag 是否已存在，已存在则递增补丁号直到不冲突
    token_env = dict(os.environ)
    while True:
        chk = subprocess.run(["git", "ls-remote", "--tags", "origin", tag], cwd=REPO, capture_output=True, text=True, env=token_env)
        if not chk.stdout.strip():
            break
        print(f"标签 {tag} 已存在，自动递增补丁号", flush=True)
        vn = bump_patch(vn)
        vc += 1
        tag = f"v{vn}"

    ks_b64 = os.environ["KEYSTORE_BASE64"]
    ks_pass = os.environ["KEYSTORE_PASSWORD"]
    alias = os.environ.get("KEY_ALIAS", "tvapi")
    key_pass = os.environ.get("KEY_PASSWORD") or ks_pass

    generic_apk = REPO / "mytv.apk"

    # 构建产物放在临时目录，仓库根目录只保留 mytv.apk；带版本号历史包只传 GitHub Releases
    with tempfile.TemporaryDirectory(prefix="tvapi_rel_") as btmp:
        versioned_apk = Path(btmp) / f"mytv-{vn}.apk"
        with tempfile.TemporaryDirectory(prefix="tvapi_ks_") as ktmp:
            ks_file = Path(ktmp) / "release.jks"
            import base64
            ks_file.write_bytes(base64.b64decode(ks_b64))
            build_apk.build(REPO, ks_file, ks_pass, alias, key_pass, vc, vn, versioned_apk)

        generic_apk.write_bytes(versioned_apk.read_bytes())
        sha = hashlib.sha256(generic_apk.read_bytes()).hexdigest()

        new_vinfo = {
            "versionCode": vc,
            "versionName": vn,
            "url": "https://heihei0007.github.io/tvapi/mytv.apk",
            "sha256": sha,
            "notes": notes,
        }
        (REPO / "version.json").write_text(json.dumps(new_vinfo, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        # 1) 先创建 Release 并上传带版本号的安装包（任何失败都不会把坏版本号推给手机）
        gh_env = dict(os.environ)
        gh_env["GH_TOKEN"] = os.environ.get("BUILD_PAT") or os.environ.get("GITHUB_TOKEN")
        run([
            "gh", "release", "create", tag,
            str(versioned_apk),
            "--repo", "heihei0007/tvapi",
            "--target", out(["git", "rev-parse", "HEAD"]),
            "--title", f"我的TV源库 v{vn}",
            "--notes", f"## 我的TV源库 v{vn}\n\n- versionCode: {vc}\n- versionName: {vn}\n- SHA-256: `{sha}`\n\n{notes}\n\n许可证：GNU GPL-3.0（详见仓库 LICENSE）\n对应完整源码（Corresponding Source）：本 Release 对应 tag `{tag}` 的 Source code (zip/tar.gz) 或仓库 `android-src/`、`android-build/` 目录（https://github.com/heihei0007/tvapi/tree/{tag}）\n",
        ], env=gh_env)

    # 2) 提交根目录 mytv.apk 与 version.json 到 main（Pages 原子同步）
    run(["git", "config", "user.name", "github-actions[bot]"])
    run(["git", "config", "user.email", "github-actions[bot]@users.noreply.github.com"])
    run(["git", "add", "version.json", "mytv.apk"])
    # 若 Release 打 tag 与 HEAD 相同，提交 main 后 tag 指向稍早 commit 也不影响（代码一致，仅 version.json 更新）
    run(["git", "commit", "-m", f"release: 自动发布我的TV源库 v{vn} (versionCode {vc})"])
    for attempt in range(3):
        try:
            run(["git", "pull", "--rebase", "origin", "main"])
            run(["git", "push", "origin", "main"])
            break
        except subprocess.CalledProcessError:
            if attempt == 2:
                raise

    print(f"发布完成: {tag} versionCode={vc} sha256={sha}", flush=True)


if __name__ == "__main__":
    main()
