#!/usr/bin/env python3
"""纯 Java 手动打包脚本（与本地打包流程 1:1 一致，供 GitHub Actions 和本地通用）。"""
import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

EXPECTED_CERT_SHA256 = "32:74:63:CA:5F:22:5B:D5:C9:83:4A:42:D0:56:8B:3C:57:E3:E7:72:F1:22:F0:48:1E:6D:B5:D3:BB:61:BB:F3"
AAPT2_URL = "https://dl.google.com/dl/android/maven2/com/android/tools/build/aapt2/8.2.0-10154469/aapt2-8.2.0-10154469-linux.jar"
R8_URL = "https://dl.google.com/dl/android/maven2/com/android/tools/r8/8.2.33/r8-8.2.33.jar"
APKSIG_URL = "https://dl.google.com/dl/android/maven2/com/android/tools/build/apksig/8.2.0/apksig-8.2.0.jar"
PLATFORM_URL = "https://dl.google.com/android/repository/platform-33_r02.zip"


def run(cmd, cwd=None):
    print("+", " ".join(str(c) for c in cmd)[:200], flush=True)
    subprocess.run([str(c) for c in cmd], cwd=cwd, check=True)


def download(url, dest):
    print(f"下载: {url}", flush=True)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=180) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f)


def ensure_tools(tdir: Path):
    tdir.mkdir(parents=True, exist_ok=True)
    aapt2 = tdir / "aapt2"
    r8 = tdir / "r8.jar"
    apksig = tdir / "apksig.jar"
    android_jar = tdir / "android.jar"
    if not aapt2.exists():
        z = tdir / "aapt2_dl.zip"
        download(AAPT2_URL, z)
        with zipfile.ZipFile(z) as zf:
            zf.extract("aapt2", tdir)
        aapt2.chmod(0o755)
        z.unlink()
    if not r8.exists():
        download(R8_URL, r8)
    if not apksig.exists():
        download(APKSIG_URL, apksig)
    if not android_jar.exists():
        z = tdir / "platform33.zip"
        download(PLATFORM_URL, z)
        with zipfile.ZipFile(z) as zf:
            member = next(n for n in zf.namelist() if n.endswith("/android.jar") and n.count("/") == 1)
            android_jar.write_bytes(zf.read(member))
        z.unlink()
    return aapt2, r8, apksig, android_jar


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def verify_fingerprint(apk: Path, work: Path):
    with zipfile.ZipFile(apk) as zf:
        certs = [n for n in zf.namelist() if n.startswith("META-INF/") and n.endswith((".RSA", ".DSA", ".EC"))]
        if not certs:
            raise RuntimeError("APK 中没有找到签名证书文件")
        cert_file = work / "cert_check.rsa"
        cert_file.write_bytes(zf.read(certs[0]))
    out = subprocess.check_output(["keytool", "-printcert", "-file", str(cert_file)], text=True)
    m = re.search(r"SHA256:\s*([0-9A-F:]+)", out)
    actual = m.group(1).strip().upper() if m else "NOT_FOUND"
    print(f"APK 证书指纹: {actual}", flush=True)
    if actual != EXPECTED_CERT_SHA256:
        raise RuntimeError(f"签名指纹不匹配！期望 {EXPECTED_CERT_SHA256}，实际 {actual}")


def build(repo: Path, keystore: Path, ks_pass: str, alias: str, key_pass: str, version_code: int, version_name: str, out_apk: Path):
    src_root = repo / "android-src"
    script_dir = repo / "android-build"
    if not (src_root / "AndroidManifest.xml").exists() or not (src_root / "res").exists():
        raise RuntimeError("android-src 目录缺少 AndroidManifest.xml 或 res 资源目录")

    with tempfile.TemporaryDirectory(prefix="tvapi_build_") as tmp:
        w = Path(tmp)
        tdir = w / "tools"
        aapt2, r8, apksig, android_jar = ensure_tools(tdir)
        pkg_dir = w / "src" / "com" / "heihei" / "tvapi"
        pkg_dir.mkdir(parents=True)
        for jf in src_root.glob("*.java"):
            shutil.copy(jf, pkg_dir / jf.name)
        shutil.copytree(src_root / "res", w / "res")
        manifest_path = w / "AndroidManifest.xml"
        shutil.copy(src_root / "AndroidManifest.xml", manifest_path)
        mtext = manifest_path.read_text(encoding="utf-8")
        mtext = re.sub(r'android:versionCode="\d+"', f'android:versionCode="{version_code}"', mtext)
        mtext = re.sub(r'android:versionName="[^"]*"', f'android:versionName="{version_name}"', mtext)
        manifest_path.write_text(mtext, encoding="utf-8")
        (w / "gen").mkdir()
        (w / "classes").mkdir()
        (w / "dex").mkdir()

        run([aapt2, "compile", "--dir", "res", "-o", "compiled.zip"], cwd=w)
        run([
            aapt2, "link", "-o", "unsigned.apk",
            "-I", android_jar,
            "--manifest", "AndroidManifest.xml",
            "--java", "gen",
            "--min-sdk-version", "21",
            "--target-sdk-version", "28",
            "--version-code", str(version_code),
            "--version-name", version_name,
            "-R", "compiled.zip",
            "--auto-add-overlay",
        ], cwd=w)

        badging = subprocess.check_output([str(aapt2), "dump", "badging", str(w / "unsigned.apk")], text=True)
        first_line = badging.splitlines()[0] if badging else ""
        print("aapt2 badging:", first_line, flush=True)
        if f"versionCode='{version_code}'" not in first_line or f"versionName='{version_name}'" not in first_line:
            raise RuntimeError(f"APK 包内版本号与目标不符！期望 versionCode={version_code} versionName={version_name}，实际: {first_line}")

        sources = [str(p) for p in w.glob("src/**/*.java")] + [str(p) for p in w.glob("gen/**/*.java")]
        run(["javac", "-encoding", "UTF-8", "-source", "8", "-target", "8", "-cp", android_jar, "-d", "classes"] + sources, cwd=w)
        run(["jar", "cf", "classes.jar", "-C", "classes", "."], cwd=w)
        run(["java", "-cp", r8, "com.android.tools.r8.D8", "--lib", android_jar, "--min-api", "21", "--output", "dex", "classes.jar"], cwd=w)

        with_dex = w / "with_dex.apk"
        shutil.copy(w / "unsigned.apk", with_dex)
        with zipfile.ZipFile(with_dex, "a", zipfile.ZIP_DEFLATED) as zf:
            zf.write(w / "dex" / "classes.dex", "classes.dex")

        run(["javac", "-encoding", "UTF-8", "-cp", apksig, "-d", str(w / "sigtools"), str(script_dir / "SignTool.java")], cwd=w)
        run([
            "java", "-cp", str(w / "sigtools") + os.pathsep + str(apksig), "SignTool",
            keystore, ks_pass, with_dex, out_apk, alias, key_pass,
        ], cwd=w)

        verify_fingerprint(out_apk, w)
        print(f"构建完成: {out_apk} size={out_apk.stat().st_size} sha256={sha256_file(out_apk)}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keystore", required=True)
    ap.add_argument("--ks-pass", required=True)
    ap.add_argument("--key-alias", default="tvapi")
    ap.add_argument("--key-pass", default=None)
    ap.add_argument("--version-code", type=int, required=True)
    ap.add_argument("--version-name", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    repo = Path(__file__).resolve().parent.parent
    key_pass = args.key_pass if args.key_pass else args.ks_pass
    build(repo, Path(args.keystore), args.ks_pass, args.key_alias, key_pass, args.version_code, args.version_name, Path(args.out).resolve())


if __name__ == "__main__":
    main()
