"""Product repos made by the harness (Final 3: "build and traceability").

For every build or change order the harness, not a person:
1. opens an issue for the order (on GitHub when a bot token is set, else issues/<n>.md),
2. writes the product into its own git repo: the mold, the engine it runs, RELEASES.md,
3. commits as the bot ("<version>: <order> (#<issue>, run <run_id>)"),
4. pushes to the product's remote when one is configured.
The commit sha and repo URL go back to Sim Hours in the release.

Settings (.env):
  PRODUCTS_DIR         where product repos live (default ../products, outside this repo)
  PRODUCT_GIT_BASE     e.g. https://github.com/nole-project-bot  -> remote <base>/<slug>.git
  BOT_GITHUB_TOKEN     the bot account's token; used only in a request header, never logged
  BOT_NAME / BOT_EMAIL the commit author (defaults: the bot's name, GitHub noreply address)
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path

import httpx2 as httpx

log = logging.getLogger(__name__)

HARNESS_ROOT = Path(__file__).resolve().parents[2]
ENGINE_FILES = {
    "generic": ["src/week_2_harness/generic_app.py", "src/week_2_harness/model.py"],
    "halden": ["src/week_2_harness/refund_desk/decide.py", "src/week_2_harness/refund_desk/policy.py",
               "src/week_2_harness/refund_desk/app.py"],
}


def slug(product_id: str, client: str = "") -> str:
    base = re.sub(r"[^a-z0-9]+", "-", (client or product_id).lower()).strip("-")
    return (base or "product")[:60]


def products_dir() -> Path:
    return Path(os.environ.get("PRODUCTS_DIR", HARNESS_ROOT.parent / "products"))


def _bot() -> tuple[str, str]:
    return (os.environ.get("BOT_NAME", "Nole AI Factory Bot"),
            os.environ.get("BOT_EMAIL", "nole-project-bot@users.noreply.github.com"))


def _token() -> str | None:
    return os.environ.get("BOT_GITHUB_TOKEN") or None


def _git(repo: Path, *args: str, check: bool = True) -> str:
    name, email = _bot()
    cmd = ["git", "-c", f"user.name={name}", "-c", f"user.email={email}"]
    tok = _token()
    if tok and args and args[0] == "push":
        basic = base64.b64encode(f"x-access-token:{tok}".encode()).decode()
        cmd += ["-c", f"http.extraheader=Authorization: Basic {basic}"]
    out = subprocess.run([*cmd, *args], cwd=repo, capture_output=True, text=True, timeout=60)
    if check and out.returncode != 0:
        # never echo the command (it may hold the header); only git's own message
        raise RuntimeError(f"git {args[0]} failed: {out.stderr.strip()[:300]}")
    return out.stdout.strip()


def _remote(name: str) -> str | None:
    base = os.environ.get("PRODUCT_GIT_BASE", "").rstrip("/")
    return f"{base}/{name}.git" if base else None


def _owner_repo(remote: str | None) -> tuple[str, str] | None:
    m = re.match(r"https://github\.com/([^/]+)/([^/]+?)(?:\.git)?$", remote or "")
    return (m.group(1), m.group(2)) if m else None


def ensure_repo(name: str) -> Path:
    repo = products_dir() / name
    repo.mkdir(parents=True, exist_ok=True)
    if not (repo / ".git").exists():
        _git(repo, "init", "-b", "main")
        (repo / "README.md").write_text(
            f"# {name}\n\nMade and maintained by the Week 2 harness (an AI software factory).\n"
            "Every commit names the issue and the Sim Hours run that caused it.\n"
            "- `mold.json`: what discovery learned (rules with sources, numbers, defaults marked)\n"
            "- `app/`: the engine this product runs\n- `issues/`: one file per order\n"
            "- `RELEASES.md`: every version, its run and commit\n", encoding="utf-8")
    remote = _remote(name)
    if remote and not _git(repo, "remote", check=False):
        _git(repo, "remote", "add", "origin", remote)
    return repo


def _next_issue_number(repo: Path) -> int:
    nums = [int(p.stem) for p in (repo / "issues").glob("*.md") if p.stem.isdigit()]
    return max(nums, default=0) + 1


def ensure_remote_repo(name: str) -> None:
    """Create the public repo on the bot's account if it is missing (needs BOT_GITHUB_TOKEN)."""
    owner_repo = _owner_repo(_remote(name))
    if not (_token() and owner_repo):
        return
    h = {"Authorization": f"Bearer {_token()}", "Accept": "application/vnd.github+json"}
    try:
        if httpx.get(f"https://api.github.com/repos/{owner_repo[0]}/{owner_repo[1]}", headers=h,
                     timeout=20).status_code == 404:
            r = httpx.post("https://api.github.com/user/repos", headers=h, timeout=20,
                           json={"name": owner_repo[1], "private": False, "has_issues": True,
                                 "description": "Made by the Week 2 harness (AI software factory)"})
            log.info("created GitHub repo %s/%s: HTTP %s", *owner_repo, r.status_code)
    except httpx.HTTPError as exc:
        log.warning("could not check/create GitHub repo (%s)", type(exc).__name__)


def open_issue(repo: Path, name: str, title: str, body: str, remote: bool = True) -> tuple[int, str | None]:
    """GitHub issue when the bot token and remote allow it; the local file is written either way."""
    number, url = _next_issue_number(repo), None
    owner_repo = _owner_repo(_remote(name))
    if remote and _token() and owner_repo:
        try:
            r = httpx.post(f"https://api.github.com/repos/{owner_repo[0]}/{owner_repo[1]}/issues",
                           headers={"Authorization": f"Bearer {_token()}",
                                    "Accept": "application/vnd.github+json"},
                           json={"title": title, "body": body}, timeout=20)
            if r.status_code < 300:
                number, url = int(r.json()["number"]), r.json().get("html_url")
            else:
                log.warning("GitHub issue not created (HTTP %s); kept as a file", r.status_code)
        except httpx.HTTPError as exc:
            log.warning("GitHub issue not created (%s); kept as a file", type(exc).__name__)
    (repo / "issues").mkdir(exist_ok=True)
    (repo / "issues" / f"{number}.md").write_text(
        f"# #{number} {title}\n\n{body}\n" + (f"\nGitHub: {url}\n" if url else ""), encoding="utf-8")
    return number, url


def build_product(*, product_id: str, client: str, kind: str, order_id: str, run_id: str, version: str,
                  engine: str, mold_path: Path | None, request_text: str, virtual_now: str,
                  publish_now: bool = True) -> dict:
    """Write, commit and (if configured) push one release of the product. Returns
    {repo, repo_url, commit_sha, issue, pushed}."""
    name = slug(product_id, client)
    repo = ensure_repo(name)
    title = f"{'Build' if kind == 'new_product' else 'Change'} {version}: order {order_id}"
    body = (f"Order `{order_id}` ({kind}) from Sim Hours run `{run_id}` at virtual time {virtual_now}.\n\n"
            f"Request:\n\n> " + (request_text or "(none)").replace("\n", "\n> ")[:3000])
    if publish_now:
        ensure_remote_repo(name)
    number, issue_url = open_issue(repo, name, title, body, remote=publish_now)

    if mold_path and Path(mold_path).exists():
        shutil.copy(mold_path, repo / "mold.json")
    app = repo / "app"
    app.mkdir(exist_ok=True)
    for rel in ENGINE_FILES.get(engine, []):
        src = HARNESS_ROOT / rel
        if src.exists():
            shutil.copy(src, app / src.name)
    with (repo / "RELEASES.md").open("a", encoding="utf-8") as f:
        if f.tell() == 0:
            f.write("# Releases\n\n| version | order | issue | run | virtual time | engine |\n|---|---|---|---|---|---|\n")
        f.write(f"| {version} | {order_id} | #{number} | {run_id} | {virtual_now} | {engine} |\n")

    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", f"{version}: {title} (#{number}, run {run_id})\n\n"
                               f"Made by the harness for order {order_id}. Closes #{number}.")
    sha = _git(repo, "rev-parse", "HEAD")
    pushed, remote = False, _remote(name)
    if remote and publish_now:
        pushed = push(repo, name)
    out = {"repo": str(repo), "repo_url": remote.removesuffix(".git") if remote else None,
           "commit_sha": sha, "issue": number, "issue_url": issue_url, "pushed": pushed,
           "name": name, "title": title, "body": body}
    log.info("product %s %s committed %s (issue #%s, pushed=%s)", name, version, sha[:10], number, pushed)
    return out


def push(repo: Path, name: str) -> bool:
    try:
        _git(repo, "push", "-u", "origin", "main")
        return True
    except (RuntimeError, subprocess.SubprocessError) as exc:
        log.warning("push of %s failed: %s", name, exc)
        return False


def publish(result: dict) -> dict:
    """The slow, network part, done AFTER the release is live: create the GitHub repo if needed,
    open the GitHub issue for this order (same title/body as issues/<n>.md), push the commits."""
    name, repo = result["name"], Path(result["repo"])
    if not _remote(name):
        return result
    ensure_remote_repo(name)
    owner_repo = _owner_repo(_remote(name))
    if _token() and owner_repo and not result.get("issue_url"):
        try:
            r = httpx.post(f"https://api.github.com/repos/{owner_repo[0]}/{owner_repo[1]}/issues",
                           headers={"Authorization": f"Bearer {_token()}", "Accept": "application/vnd.github+json"},
                           json={"title": result["title"], "body": result["body"]}, timeout=20)
            if r.status_code < 300:
                result["issue_url"] = r.json().get("html_url")
                if int(r.json()["number"]) != int(result["issue"]):
                    log.warning("GitHub numbered the issue #%s, the commit names #%s", r.json()["number"],
                                result["issue"])
        except httpx.HTTPError as exc:
            log.warning("GitHub issue not created (%s)", type(exc).__name__)
    result["pushed"] = push(repo, name)
    log.info("published %s: pushed=%s", name, result["pushed"])
    return result


def summary(result: dict) -> str:
    return json.dumps({k: result[k] for k in ("commit_sha", "issue", "pushed")})
