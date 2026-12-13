# CI, security and recovery

[Русский](CI_AND_SECURITY.md) · [Automation](AUTOMATION.en.md)

## Checks

[CI](../.github/workflows/ci.yml) runs on pushes and PRs. `test` runs offline unit tests (including the checked-out driver, patches, both README tables and Manifest inventories) and checks whitespace. `pkgcheck` scans both packages. From the repository root with Git, Python and a configured Gentoo master:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
pkgcheck scan --exit=error,warning,-DuplicateFiles sys-apps/asus-numberpad-driver
pkgcheck scan --exit=error,warning dev-python/python-periphery
git diff --check
```

The driver scan reports `DuplicateFiles` without failing on it: the policy check rejects identical files except the two retained per-version shutdown patches. No exception applies to `python-periphery`.

Tests use disposable Git repositories and mock GitHub and Gentoo execution. Never commit generated metadata caches.

## Permissions and acceptance

CI, Discover and Prepare cannot write remotely. Checkout does not persist credentials. Publish alone uses `actions: read`, `contents: write` and `pull-requests: write` after successful Prepare in a trusted `main` workflow. It checks repository, origin, base, run, attempt, artifact ID and digest, rechecks upstream and archive, validates the exact staged tree and rechecks conflicts before writing. Artifact files are data only.

Stage 07: verify protection against deletion, direct pushes and force pushes, required `test` and `pkgcheck`, bypass rights and Draft PR permissions. These are requirements, not verified settings. Approve an automation PR's CI run if necessary. Never bypass missing, skipped or failed checks. The owner reviews the exact head, base, diff, source and checks, verifies installation on Wayland, tests the actual device and layout, service startup and clean shutdown, then merges manually. Review device access separately.

## Recovery

Inspect the run summary, last confirmed step, current `main`, candidate ref and open PRs. Unknown state is not absence. Fix conflicts manually; never force-push. If a push succeeded but PR creation failed, retry the failed Publish job in the same run with the original successful Prepare artifact. Only the exact tree with the sole original parent can be reused, without changing the branch. An existing PR must be the matching open draft. Closed PRs alone do not block preparation. For a stale base, expired artifact or mismatched branch, stop for owner review of any leftover ref before starting again from current `main`. No automatic cleanup.
