"""Prepare a verified official stable me3 release for CI and local builds."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
import urllib.request
import uuid
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "garyttierney/me3"
ASSET = "me3-windows-amd64.zip"
REQUIRED = ("bin/me3.exe", "bin/me3-launcher.exe", "bin/me3_mod_host.dll",
            "LICENSE-MIT", "LICENSE-APACHE")
TAG = re.compile(r"v\d+\.\d+\.\d+")


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def select_asset(release: dict) -> tuple[str, str, str]:
    tag = str(release.get("tag_name", ""))
    if not TAG.fullmatch(tag) or release.get("draft") or release.get("prerelease"):
        raise ValueError("me3 必须为正式稳定发行版")
    matches = [asset for asset in release.get("assets", []) if asset.get("name") == ASSET]
    if len(matches) != 1:
        raise ValueError(f"me3 {tag} 缺少唯一的 {ASSET}")
    asset = matches[0]
    url = f"https://github.com/{REPOSITORY}/releases/download/{tag}/{ASSET}"
    if asset.get("browser_download_url") != url:
        raise ValueError("me3 下载地址不是预期的官方发行资源")
    digest = str(asset.get("digest", ""))
    if not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest):
        raise ValueError("官方资源未提供 SHA-256 摘要，已停止下载")
    return tag, url, digest.split(":", 1)[1].lower()


def check_cli(me3_root: Path, cache: Path, tag: str) -> None:
    """Inspect help/version only; never start a game session."""
    state = cache / "me3-cli-check"
    state.mkdir(parents=True, exist_ok=True)
    environment = os.environ.copy()
    for name in ("LOCALAPPDATA", "APPDATA", "TEMP", "TMP"):
        target = state / name.lower()
        target.mkdir(exist_ok=True)
        environment[name] = str(target)

    def run(arguments: list[str]) -> str:
        result = subprocess.run([str(me3_root / "bin/me3.exe"), *arguments], cwd=state,
                                env=environment, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=20,
                                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
        if result.returncode:
            raise RuntimeError(f"me3 接口检查失败：{' '.join(arguments)}\n{result.stderr[-1200:]}")
        return result.stdout + result.stderr

    if tag.lstrip("v") not in run(["--version"]):
        raise RuntimeError("me3 命令行版本与下载记录不一致")
    global_help = run(["--help"])
    launch_help = run(["launch", "--help"])
    for text, options in ((global_help, ("--config-file", "--profile-dir", "--crash-reporting")),
                          (launch_help, ("--profile", "--game", "--exe"))):
        for option in options:
            if option not in text:
                raise RuntimeError(f"新版 me3 缺少 {option}，已停止打包")


def install_archive(archive: Path, destination: Path, tag: str, url: str, digest: str) -> dict:
    if sha256(archive) != digest:
        raise ValueError("me3 压缩包 SHA-256 与官方摘要不一致")
    destination.mkdir(parents=True, exist_ok=True)
    manifest = {"repository": REPOSITORY, "version": tag, "asset": ASSET,
                "url": url, "archiveSha256": digest, "files": {}}
    # Fixed names avoid extracting arbitrary ZIP paths, symlinks or installer scripts.
    with zipfile.ZipFile(archive) as source, tempfile.TemporaryDirectory(dir=destination) as folder:
        stage = Path(folder)
        for name in REQUIRED:
            entries = [info for info in source.infolist() if info.filename == name]
            if len(entries) != 1 or entries[0].file_size > 100 * 1024 * 1024:
                raise ValueError(f"me3 发行包缺少或重复所需文件：{name}")
            data = source.read(entries[0])
            if name.startswith("bin/") and not data.startswith(b"MZ"):
                raise ValueError(f"me3 组件不是 Windows PE 文件：{name}")
            path = stage / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            manifest["files"][name] = hashlib.sha256(data).hexdigest()
        if sys.platform == "win32":
            check_cli(stage, archive.parent, tag)
        for name in REQUIRED:
            target = destination / name
            target.parent.mkdir(parents=True, exist_ok=True)
            # Create replacements in the final directory so Windows does not retain
            # the private staging directory's restrictive inherited ACLs.
            replacement = target.with_name(f".{target.name}.{uuid.uuid4().hex}.new")
            try:
                replacement.write_bytes((stage / name).read_bytes())
                os.replace(replacement, target)
            finally:
                replacement.unlink(missing_ok=True)
    (destination / "release.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def verify_install(destination: Path) -> dict:
    manifest = json.loads((destination / "release.json").read_text(encoding="utf-8"))
    if manifest.get("repository") != REPOSITORY or not TAG.fullmatch(str(manifest.get("version", ""))):
        raise ValueError("me3 安装来源记录无效，请重新运行下载器")
    for name in REQUIRED:
        if sha256(destination / name) != manifest.get("files", {}).get(name):
            raise ValueError(f"me3 文件与安装记录不一致：{name}")
    config = destination / "config/me3.toml"
    if not config.is_file():
        raise ValueError("缺少项目专用的 me3 离线配置")
    if tomllib.loads(config.read_text(encoding="utf-8")).get("crash_reporting") is not False:
        raise ValueError("me3 隔离配置必须关闭崩溃上报")
    return manifest


def fetch(version: str, proxy: str = "") -> dict:
    if version != "latest" and not TAG.fullmatch(version):
        raise ValueError("版本应为 latest 或 vX.Y.Z")
    cache = ROOT / "build"
    destination = ROOT / "merchant_container/me3"
    cache.mkdir(exist_ok=True)
    opener = (urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
              if proxy else urllib.request.build_opener())
    metadata = cache / f"me3-{version}-release.json"
    if version != "latest" and metadata.is_file():
        release = json.loads(metadata.read_text(encoding="utf-8"))
    else:
        suffix = "latest" if version == "latest" else f"tags/{version}"
        headers = {"User-Agent": "Nightvassal-build", "Accept": "application/vnd.github+json"}
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        request = urllib.request.Request(f"https://api.github.com/repos/{REPOSITORY}/releases/{suffix}", headers=headers)
        with opener.open(request, timeout=45) as response:
            release = json.load(response)
    tag, url, digest = select_asset(release)
    if version != "latest" and tag != version:
        raise ValueError("me3 返回的发行版本与指定版本不一致")
    (cache / f"me3-{tag}-release.json").write_text(json.dumps(release, indent=2) + "\n", encoding="utf-8")
    archive = cache / f"me3-{tag}-windows-amd64.zip"
    if not archive.is_file() or sha256(archive) != digest:
        partial = archive.with_suffix(".download")
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "Nightvassal-build"})
            with opener.open(request, timeout=90) as response, partial.open("wb") as target:
                while block := response.read(1024 * 1024):
                    target.write(block)
            if sha256(partial) != digest:
                raise ValueError("下载的 me3 压缩包未通过官方 SHA-256 校验")
            os.replace(partial, archive)
        finally:
            partial.unlink(missing_ok=True)
    return install_archive(archive, destination, tag, url, digest)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default="latest")
    parser.add_argument("--proxy", default="", help="Optional HTTP proxy endpoint")
    parser.add_argument("--verify", action="store_true", help="Verify installation without network access")
    args = parser.parse_args()
    try:
        manifest = verify_install(ROOT / "merchant_container/me3") if args.verify else fetch(args.version, args.proxy)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, subprocess.SubprocessError, RuntimeError) as error:
        parser.exit(1, f"me3 preparation failed: {error}\n")
    print(f"me3 {manifest['version']} ready; SHA-256 {manifest['archiveSha256']}")


if __name__ == "__main__":
    main()
