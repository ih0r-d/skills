"""Preview release preparation or apply it from the protected GitHub workflow."""

from __future__ import annotations

import argparse
from base64 import b64encode
from dataclasses import dataclass
import difflib
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from . import changelog
from .github import GitHub, GitHubError, RETRY_DELAYS, SHA
from . import publish as release
from .candidate import (
    Candidate, proposed_snapshot, read_candidate, release_metadata_files, render, require_published_preparation,
    source_file, verify,
)
from .plan import PREPARATION_FILES, Plan, verify_preparation_source
from toolkit import installer as skills
from toolkit.installer import SkillError, version_parts
from toolkit import versioning

BRANCH = "release/prepare"
REF = f"refs/heads/{BRANCH}"
BOT_EMAIL = "41898282+github-actions[bot]@users.noreply.github.com"
COMMIT_MARKER = "Release-Preparation: automated-v1"
PULL_MARKER = "<!-- engineering-agent-skills-release-preparation -->"


def require_same_remote(remote: str) -> None:
    fetch = versioning.git("remote", "get-url", "--all", remote).decode().splitlines()
    push = versioning.git("remote", "get-url", "--push", "--all", remote).decode().splitlines()
    if len(fetch) != 1 or fetch != push:
        raise SkillError(f"Configure one identical fetch and push URL for {remote}")


def network_git(args: list[str], *, config: dict[str, str] | None = None) -> str:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ALLOW_PROTOCOL": "https:ssh:file"}
    if config:
        env["GIT_CONFIG_COUNT"] = str(len(config))
        for index, (key, value) in enumerate(config.items()):
            env[f"GIT_CONFIG_KEY_{index}"] = key
            env[f"GIT_CONFIG_VALUE_{index}"] = value
    return subprocess.run(["git", *args], cwd=skills.REPOSITORY, env=env, capture_output=True,
                          check=True, text=True, timeout=30).stdout


def resolve_source(revision: str) -> str:
    try:
        return versioning.git("rev-parse", "--verify", "--end-of-options", f"{revision}^{{commit}}").decode().strip()
    except SkillError as error:
        raise SkillError(f"Cannot resolve {revision!r}. Choose a local Git commit, branch, or tag.") from error


@dataclass(frozen=True)
class Proposal:
    candidate: Candidate
    files: dict[str, str]
    summary: str
    diff: str

    @property
    def digest(self) -> str:
        return hashlib.sha256(json.dumps(self.files, sort_keys=True).encode()).hexdigest()


def targets_from_request(snapshot, env: dict[str, str]) -> dict[str, str]:
    mode = env.get("PREPARE_MODE", "toolkit")
    names = release.csv(env.get("PREPARE_SKILLS", ""), "Skills")
    all_skills = release.flag(env, "PREPARE_ALL_SKILLS")
    if mode != "toolkit" or names or all_skills:
        raise SkillError("New releases use one unified toolkit version and the v<VERSION> tag")
    current = snapshot.catalog["version"]
    arguments = release.csv(env.get("PREPARE_VERSIONS", ""), "Version decisions")
    if release.flag(env, "PREPARE_INITIAL"):
        if arguments:
            raise SkillError("Initial preparation preserves the toolkit version. Leave version decisions empty.")
        return {"toolkit": current}

    name, _, value = arguments[0].partition("=") if len(arguments) == 1 else ("", "", "")
    if name != "toolkit" or not value:
        raise SkillError("Use one toolkit version decision (toolkit=keep|patch|minor|major|VERSION)")
    target = (versioning.increment(current, value) if value in versioning.INCREMENTS else
              current if value == "keep" else value)
    if version_parts(target) < version_parts(current):
        raise SkillError(f"toolkit: target {target} downgrades {current}")
    return {"toolkit": target}


def prepare_proposal(source: str, remote: GitHub, env: dict[str, str]) -> Proposal:
    _, before = versioning.baseline_snapshot(source)
    if before.catalog["version"] is None:
        raise SkillError("Main must contain a versioned catalog")
    versions = targets_from_request(before, env)
    history = release.released_history(remote)
    existing = read_candidate(source_file(source, "CHANGELOG.md"), allow_unreleased=True)
    if existing:
        require_published_preparation(existing, history)
    if release.flag(env, "PREPARE_INITIAL") and history.toolkit:
        raise SkillError("Initial mode requires no published toolkit baseline")

    snapshot = proposed_snapshot(before, versions)
    candidate = Candidate(source, versions, {tag: record.commit for tag, record in history.published.items()}, {})
    plan = Plan(source, snapshot, candidate.targets)
    commits = {target.tag: remote.tag_commit(target.tag) for target in plan.targets}
    release.check_plan(plan, history, commits.get)
    for target in plan.targets:
        if target.tag in history.releases or commits[target.tag] is not None:
            raise SkillError(f"Release identity {target.tag} already exists. Inspect releases, drafts, and tags.")
    files = release_metadata_files(candidate, snapshot)
    files["CHANGELOG.md"] = render(candidate, snapshot, history)
    diff = []
    for name in PREPARATION_FILES:
        previous = source_file(source, name)
        diff.extend(difflib.unified_diff(previous.splitlines(keepends=True), files[name].splitlines(keepends=True),
                                         f"a/{name}", f"b/{name}"))
    lines = ["## Release preparation", "", f"Source revision: `{source}`",
             f"Scope: **{env.get('PREPARE_MODE', 'toolkit')}**", "",
             "| Component | Published version | Main version | Target version | Package change | Expected tag |",
             "| --- | --- | --- | --- | --- | --- |"]
    for name in sorted({"toolkit", *snapshot.packages}):
        is_toolkit = name == "toolkit"
        baseline = history.toolkit if is_toolkit else history.skills.get(name)
        old = before.catalog["version"] if is_toolkit else before.packages[name].version
        new = snapshot.catalog["version"] if is_toolkit else snapshot.packages[name].version
        published = (baseline.snapshot.catalog["version"] if is_toolkit else
                     baseline.snapshot.packages[name].version) if baseline else "unpublished"
        if baseline is None:
            change = "initial"
        elif is_toolkit:
            changed = (baseline.snapshot.packages != snapshot.packages
                       or baseline.snapshot.catalog["categories"] != snapshot.catalog["categories"]
                       or baseline.snapshot.workflow_files != snapshot.workflow_files
                       or baseline.snapshot.distribution_files != snapshot.distribution_files)
            change = "changed" if changed else "unchanged"
        else:
            changed = (baseline.snapshot.packages[name].files != snapshot.packages[name].files
                       or baseline.snapshot.distribution_files != snapshot.distribution_files)
            change = "changed" if changed else "unchanged"
        tag = next((t.tag for t in plan.targets if (t.skill or "toolkit") == name), "toolkit snapshot only")
        lines.append(f"| {name} | {published} | {old} | {new} | {change} | `{tag}` |")
    if history.toolkit:
        removed = sorted(history.toolkit.snapshot.packages.keys() - snapshot.packages.keys())
        if removed:
            lines.extend(["", "Skills removed from the toolkit snapshot: " + ", ".join(removed)])
    changed_files = [name for name in PREPARATION_FILES if source_file(source, name) != files[name]]
    recorded = read_candidate(files["CHANGELOG.md"])
    lines.extend(["", f"Generated changes: {', '.join(changed_files)}.", "",
                  "### Changelog summary", ""])
    for tag, changes in recorded.changes.items():
        count = sum(line.startswith("- ") for line in changes.splitlines())
        lines.append(f"- `{tag}`: {count} changelog bullet points.")
    lines.extend(["", "Validation: published baselines, version transitions, tag conflicts, and deterministic changelog passed.",
                  "", "Review the generated changelog for the release notes. Merge only after required checks pass.", ""])
    return Proposal(candidate, files, "\n".join(lines), "".join(diff))


def current_main(remote: GitHub) -> str:
    name, tip, protected = remote.default_branch()
    if name != "main" or not protected or not SHA.fullmatch(tip):
        raise SkillError("Release preparation requires main to be the protected default branch")
    return tip


def select_source(remote: GitHub, revision: str | None) -> str:
    source = current_main(remote)
    if revision and source != revision:
        raise SkillError("Main advanced since preparation started. Start a new preview from main.")
    if versioning.git("rev-parse", "--verify", f"{source}^{{commit}}").decode().strip() != source:
        raise SkillError("Fetch the verified main revision before preparing the release")
    return source


def git_transport(remote: GitHub, args: list[str]) -> str:
    value = b64encode(f"x-access-token:{remote.token}".encode()).decode()
    try:
        return network_git(["-c", "core.hooksPath=/dev/null", *args], config={
            "http.https://github.com/.extraheader": f"AUTHORIZATION: basic {value}",
            "credential.helper": "",
        })
    except (OSError, subprocess.SubprocessError) as error:
        raise SkillError("Git could not confirm the preparation branch operation. Inspect the branch and rerun.") from error


def branch_tip(remote: GitHub) -> str | None:
    result = git_transport(remote, ["ls-remote", "--refs", "--", "origin", REF]).splitlines()
    if not result:
        return None
    oid, separator, ref = result[0].partition("\t")
    if len(result) != 1 or not separator or ref != REF or not SHA.fullmatch(oid):
        raise SkillError("Git did not return the exact preparation branch")
    return oid


def assert_managed(source: str, head: str, remote: GitHub) -> None:
    log = versioning.git("log", "-z", "--format=%ae%x00%B", f"{source}..{head}").decode().split("\0")
    tip = versioning.git("show", "-s", "--format=%ae%x00%B", head).decode().split("\0", 1)
    if any(author != BOT_EMAIL or COMMIT_MARKER not in message.splitlines()
           for author, message in [tip, *zip(log[::2], log[1::2])]):
        raise SkillError("The preparation branch contains unrelated commits. Inspect it before retrying.")
    candidate = read_candidate(source_file(head, "CHANGELOG.md"))
    if candidate is None:
        raise SkillError("The existing preparation branch has no release metadata")
    history = release.released_history(remote)
    published = history.published.get(f"v{candidate.versions.get('toolkit', '')}")
    if published is not None or candidate.versions.keys() != {"toolkit"}:
        # A bot branch can survive a squash merge or a change to the release renderer.
        verify_preparation_source(candidate.source, head)
        if published is None or versioning.git("rev-parse", f"{head}^{{tree}}") != versioning.git(
                "rev-parse", f"{published.commit}^{{tree}}"):
            raise SkillError("The preparation branch does not match a verified published toolkit tree")
        return
    _, snapshot = versioning.baseline_snapshot(head)
    verify(Plan(head, snapshot, candidate.targets), history, regenerate=True)


def make_commit(proposal: Proposal, head: str | None) -> str:
    source = proposal.candidate.source
    with tempfile.TemporaryDirectory() as directory:
        index = str(Path(directory) / "index")
        env = {"GIT_INDEX_FILE": index,
               **{f"GIT_{role}_NAME": "github-actions[bot]" for role in ("AUTHOR", "COMMITTER")},
               **{f"GIT_{role}_EMAIL": BOT_EMAIL for role in ("AUTHOR", "COMMITTER")}}
        versioning.git("read-tree", source, overrides=env)
        for name, content in proposal.files.items():
            blob = versioning.git("hash-object", "-w", "--stdin", input_data=content.encode()).decode().strip()
            versioning.git("update-index", "--add", "--cacheinfo", f"100644,{blob},{name}", overrides=env)
        tree = versioning.git("write-tree", overrides=env).decode().strip()
        # A previous squash may leave an old bot commit outside main. Including it
        # as a parent makes its subject eligible for the next squash message.
        if head and versioning.git("show", "-s", "--format=%T%n%P%n%s", head).decode().splitlines() == [
                tree, source, proposal.candidate.commit_message]:
            return head
        return versioning.git("-c", "commit.gpgSign=false", "commit-tree", tree, "-p", source,
                              "-m", proposal.candidate.commit_message, "-m", COMMIT_MARKER, overrides=env).decode().strip()


def pull_record(remote: GitHub) -> dict | None:
    existing = remote.preparation_pulls(BRANCH)
    if not existing:
        return None
    if len(existing) != 1:
        raise SkillError("Multiple open pull requests use the release preparation branch. Reconcile them manually.")
    pull = existing[0]
    if (type(pull.get("number")) is not int or pull["number"] < 1
            or not isinstance(pull.get("body"), str) or not pull["body"].startswith(PULL_MARKER + "\n")
            or pull["head"]["ref"] != BRANCH or pull["base"]["ref"] != "main"
            or any(pull[side]["repo"]["full_name"].lower() != remote.repository.lower() for side in ("head", "base"))):
        raise SkillError("An unrelated pull request uses the preparation branch. Inspect it before retrying.")
    return pull


def open_pull(remote: GitHub, proposal: Proposal, head: str) -> int:
    title = proposal.candidate.commit_message
    body = f"{PULL_MARKER}\n\n{proposal.summary}\nSource revision validation: passed in GitHub Actions.\n"
    current = pull_record(remote)
    if current and current["head"]["sha"] != head:
        # GitHub may still be resolving the just-pushed branch.
        for delay in RETRY_DELAYS:
            time.sleep(delay)
            current = pull_record(remote)
            if current and current["head"]["sha"] == head:
                break
        else:
            raise SkillError("The preparation pull request head has not caught up. Inspect it and rerun.")
    if current and current["title"] == title and current["body"] == body:
        return current["number"]
    fields = {"title": title, "body": body}
    if current is None:
        fields.update(head=BRANCH, base="main")
    try:
        result = remote.write_preparation_pull(fields, current["number"] if current else None)
        number = result.get("number")
        if type(number) is int and number > 0:
            return number
    except GitHubError as error:
        if not error.transient and error.status != 422:
            raise
    for delay in (*RETRY_DELAYS, None):
        result = pull_record(remote)
        if result and result["head"]["sha"] == head and result["title"] == title and result["body"] == body:
            return result["number"]
        if delay is not None:
            time.sleep(delay)
    raise SkillError("Could not confirm the pull request write. Inspect open pull requests before rerunning.")


def apply(proposal: Proposal, remote: GitHub, env: dict[str, str]) -> str:
    source = proposal.candidate.source
    if (not release.flag(env, "PREPARE_APPLY") or env.get("GITHUB_ACTIONS") != "true"
            or env.get("GITHUB_EVENT_NAME") != "workflow_dispatch" or env.get("GITHUB_SHA") != source
            or env.get("GITHUB_REF") != "refs/heads/main" or not remote.token):
        raise SkillError("Apply requires a protected main workflow dispatch")
    require_same_remote("origin")
    expected_url = f"https://github.com/{remote.repository}"
    origin = versioning.git("remote", "get-url", "origin").decode().strip()
    if origin.removesuffix(".git").lower() != expected_url.lower():
        raise SkillError("The preparation workflow requires the matching GitHub HTTPS origin")

    head = branch_tip(remote)
    previous = pull_record(remote)
    if previous and previous["head"]["sha"] != head:
        raise SkillError("The preparation branch and pull request disagree. Inspect them and retry.")
    if head:
        git_transport(remote, ["fetch", "--no-tags", "--no-write-fetch-head", "--", "origin", head])
        assert_managed(source, head, remote)
    commit = make_commit(proposal, head)
    _, snapshot = versioning.baseline_snapshot(commit)
    verify(Plan(commit, snapshot, proposal.candidate.targets), release.released_history(remote), regenerate=True)
    # Re-read the source and release identities immediately before the only ref write.
    select_source(remote, source)
    if prepare_proposal(source, remote, env).digest != proposal.digest:
        raise SkillError("Published baselines changed. Run preparation preview again.")
    if branch_tip(remote) != head:
        raise SkillError("The preparation branch changed concurrently. Inspect it and retry.")
    if commit != head:
        # Replace only the verified bot branch, leased to the exact tip checked above.
        git_transport(remote, ["push", "--atomic", "--no-follow-tags", "--no-mirror",
                               f"--force-with-lease={REF}:{head or ''}", "--", "origin", f"{commit}:{REF}"])
    if branch_tip(remote) != commit:
        raise SkillError("Could not confirm the preparation branch. Inspect it before retrying.")
    select_source(remote, source)
    number = open_pull(remote, proposal, commit)
    return f"https://github.com/{remote.repository}/pull/{number}"


def write_summary(text: str) -> None:
    if destination := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(destination).open("a", encoding="utf-8") as stream:
            stream.write(text + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["preview", "apply"], nargs="?", default="preview")
    parser.add_argument("--rev", help="Require this exact main revision")
    parser.add_argument("--increment", choices=(*versioning.INCREMENTS, "keep"), default="patch")
    parser.add_argument("--report", type=Path, help="Create a new preview report directory")
    args = parser.parse_args()
    env = dict(os.environ)
    try:
        if args.command == "apply":
            env["PREPARE_VERSIONS"] = f"toolkit={args.increment}"
        repository = env.get("GITHUB_REPOSITORY") or changelog.github_repository()
        remote = GitHub(repository, env.get("GH_TOKEN", ""))
        source = select_source(remote, resolve_source(args.rev) if args.rev else env.get("GITHUB_SHA"))
        if args.command == "apply":
            remote.require_source_ci(source)
        for key, value in {"MODE": "toolkit", "SKILLS": "", "ALL_SKILLS": "false",
                           "INITIAL": "false", "VERSIONS": f"toolkit={args.increment}"}.items():
            env.setdefault(f"PREPARE_{key}", value)
        proposal = prepare_proposal(source, remote, env)
        print(proposal.summary)
        if args.command == "apply":
            url = apply(proposal, remote, env)
            print(f"Preparation pull request: {url}")
            write_summary(f"Preparation pull request: {url}\n\n{proposal.summary}")
        else:
            write_summary(proposal.summary + "\nPreview complete. No GitHub or Git refs were changed.")
            if args.report:
                args.report.mkdir()
                for name, text in {"summary.md": proposal.summary, "release.patch": proposal.diff,
                                   "CHANGELOG.md": proposal.files["CHANGELOG.md"]}.items():
                    (args.report / name).write_text(text, encoding="utf-8")
            else:
                print(proposal.diff, end="")
            if output := env.get("GITHUB_OUTPUT"):
                with Path(output).open("a", encoding="utf-8") as stream:
                    stream.write(f"revision={source}\ndigest={proposal.digest}\n")
    except (SkillError, OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError) as error:
        message = str(error) if isinstance(error, SkillError) else "Invalid preparation inputs or incomplete GitHub/Git metadata"
        print(f"ERROR: {message}", file=sys.stderr)
        write_summary(f"Release preparation stopped. {message}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
