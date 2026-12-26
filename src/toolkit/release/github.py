"""GitHub release operations used by the manually dispatched workflow."""

from __future__ import annotations

from http.client import IncompleteRead
import json
from pathlib import Path
import re
import time
from typing import Any
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

from toolkit.installer import SkillError

SHA = re.compile(r"[0-9a-f]{40}")
REQUIRED_CI_JOBS = {"validate (ubuntu-latest, 3.10)", "static-checks"}
RETRY_DELAYS = (0.5, 1, 2)
TRANSIENT = {408, 429, 500, 502, 503, 504}


class GitHubError(SkillError):
    def __init__(self, message: str, *, status: int | None = None, transient: bool = False) -> None:
        super().__init__(message)
        self.status = status
        self.transient = transient


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


class GitHub:
    def __init__(self, repository: str, token: str = "", *, public: bool = False) -> None:
        if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", repository) or not (token or public):
            raise SkillError("A GitHub repository and the workflow token are required")
        self.repository = repository
        self.token = token
        self.opener = build_opener(NoRedirect)

    def request(self, path: str, *, method: str = "GET", fields: dict[str, Any] | None = None,
                missing_ok: bool = False, raw: bytes | None = None) -> Any:
        if method != "GET" and not self.token:
            raise SkillError("A GitHub token is required for release changes")
        data = json.dumps(fields).encode() if fields is not None else None
        host = "api.github.com" if raw is None else "uploads.github.com"
        headers = {"Accept": "application/vnd.github+json",
                   "Content-Type": "application/json" if raw is None else "application/octet-stream",
                   "X-GitHub-Api-Version": "2026-03-10", "User-Agent": "engineering-agent-skills-release"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        request = Request(f"https://{host}/repos/{self.repository}{path}", data=data if raw is None else raw,
                          method=method, headers=headers)
        for delay in (*RETRY_DELAYS, None) if method == "GET" else (None,):
            try:
                return self._send(request, path, missing_ok)
            except GitHubError as error:
                if not error.transient or delay is None:
                    raise
                time.sleep(delay)
        return None

    def _send(self, request: Request, path: str, missing_ok: bool) -> Any:
        operation = f"{request.get_method()} {path}"
        try:
            with self.opener.open(request, timeout=30) as response:
                return json.load(response)
        except HTTPError as error:
            if error.code == 404 and missing_ok:
                return None
            if error.code in {301, 302, 303, 307, 308}:
                raise SkillError(
                    f"GitHub API redirected {self.repository}. Use the repository's current owner/name."
                ) from error
            # Defer to GitHub's retry window or quota reset on rate limits.
            retry = (error.code in TRANSIENT and not (error.headers or {}).get("Retry-After")
                     and (error.headers or {}).get("X-RateLimit-Remaining") != "0"
                     and error.code != 429)
            raise GitHubError(f"GitHub API returned HTTP {error.code} for {operation}",
                              status=error.code, transient=retry) from error
        except (IncompleteRead, OSError, ValueError) as error:
            raise GitHubError(f"Could not read GitHub API response for {operation}", transient=True) from error

    def pages(self, path: str) -> list[dict]:
        records = []
        ids = set()
        for page in range(1, 1001):
            separator = "&" if "?" in path else "?"
            batch = self.request(f"{path}{separator}per_page=100&page={page}")
            if not isinstance(batch, list):
                raise SkillError(f"Unexpected GitHub listing for {path}")
            for item in batch:
                if not isinstance(item, dict) or type(item.get("id")) is not int or item["id"] in ids:
                    raise SkillError(f"Incomplete or duplicated GitHub listing for {path}")
                ids.add(item["id"])
                records.append(item)
            if len(batch) < 100:
                return records
        raise SkillError(f"GitHub listing for {path} exceeded the pagination limit")

    def releases(self) -> list[dict]:
        return self.pages("/releases")

    def assets(self, release_id: int) -> list[dict]:
        return self.pages(f"/releases/{release_id}/assets")

    def release(self, release_id: int) -> dict:
        for delay in (*RETRY_DELAYS, None):
            record = self.request(f"/releases/{release_id}", missing_ok=True)
            if record is not None:
                if not isinstance(record, dict) or record.get("id") != release_id:
                    raise SkillError(f"GitHub returned a different record for release ID {release_id}")
                return record
            if delay is not None:
                time.sleep(delay)
        raise SkillError(f"GitHub release ID {release_id} is not visible. Inspect the release before retrying.")

    def default_branch(self) -> tuple[str, str, bool]:
        name = self.request("")["default_branch"]
        branch = self.request(f"/branches/{quote(name, safe='')}")
        commit = branch["commit"]["sha"]
        if branch["name"] != name or not SHA.fullmatch(commit):
            raise SkillError("GitHub did not resolve the default branch")
        return name, commit, branch.get("protected") is True

    def has_release_reviewers(self) -> bool:
        environment = self.request("/environments/release-publication", missing_ok=True)
        return bool(environment and environment.get("name") == "release-publication" and any(
            rule.get("type") == "required_reviewers" and rule.get("reviewers")
            for rule in environment.get("protection_rules", [])
        ))

    def require_source_ci(self, commit: str) -> None:
        if not SHA.fullmatch(commit):
            raise SkillError("Source CI requires a full commit SHA")
        listing = self.request(
            f"/actions/workflows/validate.yml/runs?branch=main&event=push&head_sha={commit}&per_page=100"
        )
        runs = self.complete_actions_listing(listing, "workflow_runs")
        if not runs or any(
            run.get("head_sha") != commit or run.get("head_branch") != "main" or run.get("event") != "push"
            or type(run.get("run_number")) is not int for run in runs
        ):
            raise SkillError(f"No verified Validate skills push run on main for {commit}")
        run = max(runs, key=lambda item: item["run_number"])
        if (run.get("status") != "completed"
                or type(run.get("run_attempt")) is not int or run["run_attempt"] < 1):
            raise SkillError(f"Validate skills must complete on main for {commit}")
        jobs = self.complete_actions_listing(self.request(
            f"/actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs?per_page=100"
        ), "jobs")
        for name in sorted(REQUIRED_CI_JOBS):
            matches = [job for job in jobs if job.get("name") == name]
            if len(matches) != 1 or any(matches[0].get(key) != value for key, value in {
                "run_id": run["id"], "head_sha": commit, "status": "completed", "conclusion": "success",
            }.items()):
                raise SkillError(f"Required CI job {name!r} must pass for {commit}. Rerun all CI jobs if needed.")

    @staticmethod
    def complete_actions_listing(response: Any, key: str) -> list[dict]:
        records = response.get(key) if isinstance(response, dict) else None
        if (not isinstance(records, list) or response.get("total_count") != len(records)
                or any(not isinstance(item, dict) or type(item.get("id")) is not int for item in records)):
            raise SkillError(f"Incomplete GitHub Actions listing for {key}")
        return records

    def tag_commit(self, tag: str, *, annotated: bool = False) -> str | None:
        ref = self.request(f"/git/ref/tags/{quote(tag, safe='/')}", missing_ok=True)
        if ref is None:
            return None
        if ref.get("ref") != f"refs/tags/{tag}":
            raise SkillError(f"GitHub did not return the exact tag {tag}")
        obj = ref["object"]
        if annotated and obj["type"] != "tag":
            raise SkillError(f"Release tag {tag} must be annotated")
        seen = set()
        while True:
            oid = obj["sha"]
            if not SHA.fullmatch(oid) or oid in seen or len(seen) == 16:
                raise SkillError(f"Could not resolve annotated tag {tag}")
            if obj["type"] == "commit":
                return oid
            if obj["type"] != "tag":
                raise SkillError(f"Tag {tag} does not identify a commit")
            seen.add(oid)
            obj = self.request(f"/git/tags/{oid}")["object"]

    def preparation_pulls(self, head: str) -> list[dict]:
        owner = self.repository.split("/")[0]
        return self.pages(f"/pulls?state=open&head={quote(f'{owner}:{head}', safe='')}")

    def write_preparation_pull(self, fields: dict, number: int | None = None) -> dict:
        if number is None:
            return self.request("/pulls", method="POST", fields=fields)
        return self.request(f"/pulls/{number}", method="PATCH", fields=fields)

    def create_draft(self, tag: str, commit: str, title: str, notes: Path) -> dict:
        if self.tag_commit(tag) != commit:
            raise SkillError(f"An existing tag {tag} at the verified commit is required")
        # GitHub uses the existing tag. Leaving target_commitish at the default also
        # avoids the workflow-file scope check on historical source commits.
        return self.request("/releases", method="POST", fields={
            "tag_name": tag, "name": title, "body": notes.read_text(encoding="utf-8"),
            "draft": True, "prerelease": False, "make_latest": "false",
        })

    def ensure_annotated_tag(self, tag: str, commit: str, message: str) -> None:
        """Create a release tag once; retries accept only the same immutable target."""
        existing = self.tag_commit(tag, annotated=True)
        if existing is not None:
            if existing != commit:
                raise SkillError(f"Release tag {tag} already points to a different commit")
            return
        created = self.request("/git/tags", method="POST", fields={
            "tag": tag, "message": message, "object": commit, "type": "commit",
        })
        oid = created.get("sha")
        if not isinstance(oid, str) or not SHA.fullmatch(oid):
            raise SkillError(f"GitHub did not create the annotated tag object for {tag}")
        try:
            self.request("/git/refs", method="POST", fields={"ref": f"refs/tags/{tag}", "sha": oid})
        except GitHubError:
            # Another retry may have won the create-ref race. Never move a ref.
            if self.tag_commit(tag, annotated=True) != commit:
                raise
        if self.tag_commit(tag, annotated=True) != commit:
            raise SkillError(f"Could not verify newly created release tag {tag}")

    def upload(self, release_id: int, path: Path) -> None:
        self.request(f"/releases/{release_id}/assets?name={quote(path.name, safe='')}",
                     method="POST", raw=path.read_bytes())

    def publish(self, release_id: int, *, latest: bool, branch: str) -> dict:
        return self.request(f"/releases/{release_id}", method="PATCH", fields={
            "draft": False, "make_latest": "true" if latest else "false",
            "target_commitish": branch,
        })
