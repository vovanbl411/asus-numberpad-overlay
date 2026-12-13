# Release automation

[Русский](AUTOMATION.md) · [CI and security](CI_AND_SECURITY.en.md)

## Discovery

[Release watcher](../.github/workflows/release-watcher.yml) runs daily at 06:17 UTC or manually. [Discover](../scripts/watch_release.py) uses read-only `gh api` to select the first published, non-draft, non-prerelease release in upstream API order. Only `vX.Y.Z` newer than the packaged driver qualifies. It resolves the tag to a commit and passes `release_tag`, `commit`, `tag_object` and `dry_run` to [Release update](../.github/workflows/release-update.yml). An open numberpad automation PR or matching title suppresses updates. A leftover automation branch stops discovery; see recovery before retrying.

Changed license, requirements, installer, Nix or common packaging files, incomplete trees or changed Python imports in `numberpad.py` stop automation. This comparison cannot detect an earlier move of the packaged tag, dynamic imports, changes in other code or README installation instructions. Review the upstream diff manually.

## Preparation

Run either workflow on `main` with `dry_run` enabled for a preview. Direct Release update also requires the exact latest stable tag. [Prepare](../scripts/prepare_release.py) rechecks release identity and packaging. Dry-run stops before archive download, Gentoo validation, handoff and publication.

For a real candidate, [overlay policy](../scripts/overlay_policy.py) rotates a clean clone of the exact base. The first update retains the sole driver. Later updates retire only the oldest ebuild and its unused patch. Keep the current revision including `-rN`; revisions of the same PV share a shutdown patch. Copy the ebuild and patch unchanged and refresh both README tables. `python-periphery` is checked, never rotated.

The tag archive must carry the resolved Git commit. `pkgdev manifest` and `pkgcheck` use pinned pkgcore tools. The new DIST size, BLAKE2B and SHA512 must match the verified archive; retain the fallback record unchanged. A pinned Gentoo container uses read-only inputs without credentials or network for `ebuild clean prepare` and Python compilation of the single patched `numberpad.py`. Neither proves hardware behavior. Manual updates require the same source, patch, Manifest and package checks.

## Handoff and publication

[Handoff](../scripts/release_handoff.py) checks staged paths and file modes. `release.json` binds the base, candidate tree, run, attempt, source, archive and passed checks to `candidate.patch` in one artifact. Overlay and upstream Git IDs are SHA-1; the artifact digest is SHA-256. [Publish](../scripts/publish_release.py) verifies the original successful Prepare and the exact rotation before creating `automation/numberpad-vX.Y.Z` and a Draft PR into `main`. No automatic merge.
