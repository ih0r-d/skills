"""Read one Dependabot Actions update and its exact-head push checks."""

from base64 import b64decode
import re

from toolkit.release.github import GitHub, REQUIRED_CI_JOBS, SHA

WORKFLOW = ".github/workflows/validate.yml"
PIN = re.compile(rb"( +(?:- )?uses: [A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@)([a-f0-9]{40})(?: # v[0-9.]+)?\n?")


def changes(before, after):
    """Allow only SHA replacements for existing actions in the same steps."""
    edits = []
    for old, new in zip(before.splitlines(True), after.splitlines(True), strict=True):
        if old == new:
            continue
        a, b = PIN.fullmatch(old), PIN.fullmatch(new)
        if not a or not b or a[1] != b[1] or a[2] == b[2]:
            raise ValueError("expected only existing action pin updates")
        edits.append(f"{old.strip().decode()} -> {new.strip().decode()}")
    if not edits:
        raise ValueError("empty update")
    return edits


def _workflow(get, revision):
    commit = get(f"/git/commits/{revision}")
    tree = commit["tree"]["sha"]
    if commit["sha"] != revision or not SHA.fullmatch(tree):
        raise ValueError("wrong commit")
    listing = get(f"/git/trees/{tree}?recursive=1")
    if listing["sha"] != tree or listing["truncated"] is not False:
        raise ValueError("incomplete Git tree")
    entry, = [item for item in listing["tree"] if item["path"] == WORKFLOW]
    if (entry["type"] != "blob" or entry["mode"] != "100644" or not SHA.fullmatch(entry["sha"])
            or not 0 < entry["size"] <= 65536):
        raise ValueError("expected a workflow file")
    file = get("/git/blobs/" + entry["sha"])
    if file["sha"] != entry["sha"] or file["encoding"] != "base64":
        raise ValueError("unexpected workflow blob")
    raw = b64decode("".join(file["content"].split()), validate=True)
    if len(raw) != entry["size"]:
        raise ValueError("incomplete workflow")
    others = [(item["path"], item["mode"], item["sha"]) for item in listing["tree"]
              if item["type"] != "tree" and item["path"] != WORKFLOW]
    return raw, commit["parents"], others


def _check(get, repo, head, workflow):
    if not re.fullmatch("[1-9][0-9]*", workflow):
        raise ValueError("configure a numeric Validate workflow ID")
    data = get(f"/actions/workflows/{workflow}/runs?head_sha={head}&event=push")
    run, = GitHub.complete_actions_listing(data, "workflow_runs")
    if (run["repository"]["id"] != repo or run["head_repository"]["id"] != repo
            or run["head_sha"] != head or run["path"] != WORKFLOW or run["event"] != "push"
            or run["actor"]["id"] != 49699333 or str(run["workflow_id"]) != workflow
            or run["status"] != "completed" or run["conclusion"] != "success" or run["run_attempt"] != 1):
        raise ValueError("missing or ambiguous successful Dependabot push run")
    data = get(f"/actions/runs/{run['id']}/attempts/1/jobs?per_page=100")
    jobs = GitHub.complete_actions_listing(data, "jobs")
    if (len(jobs) != len(REQUIRED_CI_JOBS) or {j["name"] for j in jobs} != REQUIRED_CI_JOBS
            or len({j["id"] for j in jobs}) != len(jobs) or any(
                j["run_id"] != run["id"] or j["head_sha"] != head or j["status"] != "completed"
                or j["conclusion"] != "success" for j in jobs)):
        raise ValueError("incomplete or unsuccessful Validate jobs")
    return run["id"]


def inspect(get, project, number, base, head):
    """Read immutable content and recheck the moving PR after CI."""
    if (type(number) is not int or number <= 0 or base == head
            or not SHA.fullmatch(base) or not SHA.fullmatch(head)):
        raise ValueError("expected a PR number and distinct full commit IDs")
    repo = int(project.repository)

    def check_pr():
        pr = get(f"/pulls/{number}")
        if (pr["number"] != number or pr["state"] != "open" or pr["draft"] is not False
                or pr["user"]["id"] != 49699333 or pr["user"]["login"] != "dependabot[bot]"
                or pr["base"]["repo"]["id"] != repo or pr["head"]["repo"]["id"] != repo
                or pr["base"]["ref"] != "main" or pr["head"]["sha"] != head or pr["base"]["sha"] != base
                or pr["changed_files"] != 1):
            raise ValueError("ineligible or stale Dependabot PR")

    check_pr()
    before, _, original = _workflow(get, base)
    after, parents, updated = _workflow(get, head)
    if original != updated or [p["sha"] for p in parents] != [base]:
        raise ValueError("expected one update directly on the pinned base")
    edits = changes(before, after)
    workflow, = project.policy.ci_checks
    run = _check(get, repo, head, workflow)
    check_pr()
    return before, after, edits, {workflow: run}
