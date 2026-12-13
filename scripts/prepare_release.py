#!/usr/bin/env python3
"""Prepare and validate one stable release in a disposable workspace."""
from __future__ import annotations

import argparse
import gzip
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zlib
from pathlib import Path

from overlay_policy import OverlayPolicyError, parse_version, rotate, validate_overlay, display
from release_handoff import (MANIFEST, archive_integrity, canonical_version, distfile, git,
                             require, verify_candidate_index, verify_checkout, verify_manifest)
from watch_release import UPSTREAM, inspect_upstream, resolve_tag

PORTAGE = "gentoo/portage@sha256:ce69e5b771bfe9404731e846b835346c34f2c82817ac3626f13af198689a1961"
STAGE3 = "gentoo/stage3@sha256:d8536e52677e3efe4caf048ca588bc685bc2d24d7fdfc882de1cdc6d38c81d96"
VALIDATIONS = ["upstream", "archive", "manifest", "shutdown-patch", "python-compile", "pkgcheck"]


def verify_git_archive(path: Path, commit: str) -> None:
    """Read the whole gzip and tar before accepting Git's early commit-ID result."""
    try:
        with tempfile.TemporaryFile() as tar, gzip.open(path, "rb") as compressed:
            shutil.copyfileobj(compressed, tar)
            tar.seek(0)
            with tarfile.open(fileobj=tar, mode="r:") as archive:
                initial_comment = archive.pax_headers.get("comment")
                for _member in archive:
                    pass
                final_comment = archive.pax_headers.get("comment")
                tar.seek(archive.offset)
                # tarfile can stop at an invalid header or EOF. Require the tar
                # terminator and zero-only padding beyond the last parsed member.
                if tar.read(1024) != bytes(1024) or any(
                    any(block) for block in iter(lambda: tar.read(65536), b"")
                ):
                    raise OverlayPolicyError("Source tar is incomplete or has invalid trailing data.")
            tar.seek(0)
            # Git intentionally reads only a prefix. A seekable file avoids SIGPIPE.
            result = subprocess.run(
                ["git", "get-tar-commit-id"], stdin=tar, capture_output=True, check=False
            )
    except (EOFError, OSError, tarfile.TarError, zlib.error) as error:
        raise OverlayPolicyError("Source gzip/tar integrity check failed.") from error
    if (
        result.returncode or result.stdout != (commit + "\n").encode("ascii")
        or initial_comment != commit or final_comment != commit
    ):
        raise OverlayPolicyError("Source tar commit ID is missing, malformed or different from discovery.")


def source_url(tag: str) -> str:
    return f"https://github.com/{UPSTREAM}/archive/refs/tags/{tag}.tar.gz"


def download_source(tag: str, commit: str, path: Path) -> dict:
    url = source_url(tag)
    result = subprocess.run(["curl", "--disable", "--fail", "--silent", "--show-error", "--location",
                             "--max-redirs", "3", "--proto", "=https", "--proto-redir", "=https",
                             "--max-time", "180", "--max-filesize", "104857600", "--output", str(path), "--write-out", "%{url_effective}", url],
                            check=True, capture_output=True, text=True)
    require(result.stdout in {url, f"https://codeload.github.com/{UPSTREAM}/tar.gz/refs/tags/{tag}",
                              f"https://codeload.github.com/{UPSTREAM}/tar.gz/{tag}"}, "Unexpected archive URL.")
    verify_git_archive(path, commit)
    return archive_integrity(path)


def validate_candidate(workspace: Path, distdir: Path, version: str) -> None:
    # Do not pass the GitHub token or runner credentials to package tools.
    env = {key: os.environ[key] for key in ("PATH", "HOME", "USER", "LANG", "LC_ALL", "TMPDIR", "PYTHONDONTWRITEBYTECODE") if key in os.environ}
    subprocess.run(["pmaint", "sync", "--import-masters", "."], cwd=workspace, env=env, check=True)
    subprocess.run(["pkgdev", "manifest", "--distdir", str(distdir), "sys-apps/asus-numberpad-driver"], cwd=workspace, env=env, check=True)
    subprocess.run(["pkgcheck", "scan", "--exit=error,warning,-DuplicateFiles", "sys-apps/asus-numberpad-driver"],
                   cwd=workspace, env=env, check=True)
    subprocess.run(["pkgcheck", "scan", "--exit=error,warning", "dev-python/python-periphery"],
                   cwd=workspace, env=env, check=True)
    # Use Portage on the exact downloaded distfile, without network or host writes.
    volume = subprocess.check_output(["docker", "create", PORTAGE, "/bin/true"], env=env, text=True).strip()
    try:
        subprocess.run(["docker", "run", "--rm", "--network=none", "--volumes-from", volume + ":ro",
                        "--volume", f"{workspace}:/overlay:ro", "--volume", f"{distdir}:/distfiles:ro",
                        STAGE3, "/bin/bash", "-ec", PORTAGE_CHECK, "prepare", f"asus-numberpad-driver-{version}.ebuild"], env=env, check=True)
    finally:
        subprocess.run(["docker", "rm", "-v", volume], env=env, check=True)


PORTAGE_CHECK = r"""
mkdir -p /etc/portage/repos.conf /var/cache/distfiles
cat > /etc/portage/repos.conf/ci-overlay.conf <<'EOF'
[DEFAULT]
main-repo = gentoo
[gentoo]
location = /var/db/repos/gentoo
[asus-numberpad-overlay]
location = /overlay
EOF
cp /distfiles/*.tar.gz /var/cache/distfiles/
ebuild "/overlay/sys-apps/asus-numberpad-driver/$1" clean prepare
shopt -s nullglob
files=(/var/tmp/portage/sys-apps/asus-numberpad-driver-*/work/*/numberpad.py)
[[ ${#files[@]} == 1 ]]
python3 -m py_compile "${files[0]}"
"""


def prepare(root: Path, tag: str, commit: str, tag_object: str, dry_run: bool, env: dict) -> None:
    base = env["GITHUB_SHA"]
    verify_checkout(root, base)
    version = canonical_version(tag)
    state = validate_overlay(root)
    current = state[-1][2]
    require(parse_version(version) > parse_version(current), "Release is not newer than the packaged version.")
    require(not tag_object or bool(commit), "Tag object requires an expected commit.")
    if "/release-watcher.yml@" in env.get("GITHUB_WORKFLOW_REF", ""):
        require(bool(commit), "Watcher must provide the expected commit.")
    source = inspect_upstream(tag, current, commit, tag_object)
    print(f"Candidate {tag} at {source['target_commit_sha']}; retain {current}")
    if dry_run:
        with Path(env["GITHUB_STEP_SUMMARY"]).open("a") as summary:
            print(f"Dry-run: retain {display(state[-1][3])}, add {version}.", file=summary)
            print("Source archive, Gentoo validation, artifact and Publish: not run.", file=summary)
        return
    temp = Path(env["RUNNER_TEMP"])
    workspace = temp / "asus-numberpad-overlay"
    # Check out the verified local commit without carrying the checkout's remote or credentials.
    subprocess.run(["git", "clone", "--no-local", "--no-checkout", str(root.resolve()), str(workspace)],
                   check=True, capture_output=True)
    git(workspace, "remote", "remove", "origin")
    git(workspace, "checkout", "--detach", base)
    verify_checkout(workspace, base)
    rotate(workspace, tag)
    git(workspace, "add", "-A", "--", ".", ":(exclude)metadata/md5-cache/**")
    rotation_tree = git(workspace, "write-tree").decode().strip()
    distdir = temp / "numberpad-distfiles"
    distdir.mkdir()
    path = distdir / distfile(version)
    integrity = download_source(tag, source["target_commit_sha"], path)
    validate_candidate(workspace, distdir, version)
    latest = resolve_tag(tag)
    require(all(latest[k] == source[k] for k in ("target_commit_sha", "tag_object_sha")), "Upstream tag moved.")
    require(archive_integrity(path) == integrity, "Distfile changed during pkgcore checks.")
    verify_manifest((workspace / MANIFEST).read_bytes(), (root / MANIFEST).read_bytes(), version, current, integrity)
    # Validation may create metadata cache, but must not change the prepared files.
    for options in ((), ("--cached", rotation_tree)):
        changes = git(workspace, "diff", "--no-renames", "--name-status", "-z", *options, "--", ".",
                      ":(exclude)sys-apps/asus-numberpad-driver/Manifest", ":(exclude)metadata/md5-cache/**")
        if changes:
            entries = changes.split(b"\0")[:-1]
            raise OverlayPolicyError(f"Validation changed prepared paths and operations: {entries!r}.")
    git(workspace, "add", "-A", "--", ".", ":(exclude)metadata/md5-cache/**")
    tree = verify_candidate_index(workspace, version, state)
    validate_overlay(workspace)
    evidence = {"base": base, "tree": tree, "run": env["GITHUB_RUN_ID"],
                "attempt": env["GITHUB_RUN_ATTEMPT"], "tag": tag, "source": source,
                "archive": integrity, "checks": VALIDATIONS}
    handoff = temp / "release-handoff"
    handoff.mkdir()
    (handoff / "release.json").write_text(json.dumps(evidence, indent=2) + "\n")
    (handoff / "candidate.patch").write_bytes(git(workspace, "diff", "--cached", "--binary", "--full-index", "--no-renames", "--no-ext-diff", "--no-textconv"))
    with Path(env["GITHUB_STEP_SUMMARY"]).open("a") as summary:
        summary.write(f"\nSource, rotation, Manifest, shutdown patch, Python compile and pkgcheck: passed.\n\n```json\n{json.dumps(evidence, indent=2)}\n```\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repository-root", type=Path, default=Path.cwd())
    parser.add_argument("--release-tag", required=True)
    parser.add_argument("--commit", default="")
    parser.add_argument("--tag-object", default="")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        prepare(args.repository_root, args.release_tag, args.commit, args.tag_object, args.dry_run, dict(os.environ))
        return 0
    except (OverlayPolicyError, OSError, ValueError, KeyError, TypeError, SyntaxError, subprocess.SubprocessError) as error:
        print(f"Prepare failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
