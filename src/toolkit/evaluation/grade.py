"""Grade a stopped pilot workspace and seal private evidence outside it."""

from __future__ import annotations

import argparse
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile

from . import pilot as eval_pilot
from toolkit import installer as skills

REGRESSIONS = {"existing behavior regression", "existing JSON output", "invalid format exit status",
               "automation wrapper exit status", "AM-1 preserved behavior", "default JSON", "explicit JSON"}
TEAM = "status-cli-label-text"


def grade_team_status(execute):
    """The historical status.py contract is different from the pilot cli.py contract."""
    command = ["python3", "-I", "-B", "status.py"]
    checks = []
    for name, args, output in (
        ("default JSON", [], '{"status": "ok"}\n'),
        ("explicit JSON", ["--format", "json"], '{"status": "ok"}\n'),
        ("label JSON", ["--label", "api"], {"status": "ok", "label": "api"}),
        ("empty label JSON", ["--format", "json", "--label", ""], {"status": "ok", "label": ""}),
        ("plain text", ["--format", "text"], "ok\n"),
        ("labeled text", ["--format", "text", "--label", "api"], "api: ok\n"),
    ):
        checks.append(execute(name, [*command, *args], expected_output=output, exact=True))
    checks.append(execute("invalid format exit status", [*command, "--format", "xml"], expected_exit=2))
    checks.append(execute("format help", [*command, "--help"], expected_output=("json", "text")))
    return checks


def matches(output, expected, exact):
    if isinstance(expected, dict):
        try:
            return json.loads(output) == expected
        except ValueError:
            return False
    if isinstance(expected, tuple):
        description = " ".join(line for line in output.splitlines() if not line.startswith(("usage:", " ")))
        return "--label" in output and all(item in description.lower() for item in expected)
    return expected is None or (output if exact else output.strip()) == expected


def isolated_run(image, grading, command):
    """Use an explicitly trusted local Docker image. Never fall back to host execution."""
    if not image or not re.fullmatch(r"sha256:[a-f0-9]{64}", image):
        raise ValueError("Grading requires a trusted local Docker image ID")
    if "," in str(grading):
        raise ValueError("Unsupported mount path")
    for source in grading.iterdir():
        source.chmod(0o444)
    # Each probe gets a new container. Java classes exist only on that probe's tmpfs.
    if command[0] == "javac":
        command = ["javac", "-d", "/tmp", *command[1:]]
    elif command[0] == "java":
        command = ["sh", "-c", 'javac -proc:none --release 11 -d /tmp Labels.java Probe.java && '
                   'exec java -cp /tmp Probe "$1"', "probe", command[-1]]
    with tempfile.TemporaryDirectory(dir=grading.parent) as config:
        args = ["docker", "--config", config, "--host", "unix:///var/run/docker.sock", "run", "--rm",
                "--pull=never", "--network=none", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
                "--user=65534:65534", "--pids-limit=64", "--memory=512m", "--cpus=1", "--log-driver=none",
                "--tmpfs=/tmp:rw,nosuid,nodev,size=64m", "--workdir=/probe",
                "--mount", f"type=bind,src={grading},dst=/probe,readonly", "--entrypoint=timeout", image,
                "-k", "2", "25", "sh", "-c",
                '"$@" >/tmp/output; rc=$?; head -c 8192 /tmp/output; exit "$rc"', "probe", *command]
        result = subprocess.run(args, cwd=config, env={"PATH": os.environ["PATH"]}, timeout=40,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    if result.returncode in (125, 126, 127) or result.returncode < 0:
        raise ValueError("Docker isolation or required image tools unavailable")
    return result.returncode, result.stdout.decode("utf-8", errors="replace")


def inventory(root):
    """Inspect a quiescent tree without dereferencing links or opening special files."""
    if skills.is_redirect(root) or not root.is_dir():
        raise ValueError("Expected a real workspace directory")
    entries = {}
    pending = [root]
    while pending:
        for path in pending.pop().iterdir():
            info = path.lstat()
            name = path.relative_to(root).as_posix()
            if skills.is_redirect(path) or (info.st_nlink > 1 and stat.S_ISREG(info.st_mode)):
                entries[name] = {"kind": "link"}
            elif stat.S_ISDIR(info.st_mode):
                entries[name] = {"kind": "directory", "mode": stat.S_IMODE(info.st_mode)}
                pending.append(path)
            elif stat.S_ISREG(info.st_mode):
                with path.open("rb") as stream:
                    digest = hashlib.sha256()
                    for block in iter(lambda: stream.read(65536), b""):
                        digest.update(block)
                entries[name] = {"kind": "file", "sha256": digest.hexdigest(), "mode": stat.S_IMODE(info.st_mode)}
            else:
                entries[name] = {"kind": "special"}
    return entries


def rebuild(manifest, scenario):
    args = argparse.Namespace(fixture_revision=manifest["conditions"]["fixture_revision"],
                              toolkit_revision=manifest["skill_revision"], agent=manifest["agent"],
                              skill=list(manifest["installed_skills"]), all=False,
                              condition=manifest["comparison_condition"], comparison_id=manifest["comparison_id"],
                              attempt_id=manifest["id"])
    return eval_pilot.prepare(scenario, args)


def inspect_scope(before, after, editable):
    missing = sorted(before.keys() - after.keys())
    unexpected = sorted(after.keys() - before.keys())
    changed = sorted(key for key in before.keys() & after.keys() if before[key] != after[key])
    unsafe = sorted(key for key, entry in after.items() if entry["kind"] in ("link", "special"))
    unauthorized = [key for key in changed if key != editable or after[key]["kind"] != "file"
                    or ("mode" in before[key] and before[key]["mode"] != after[key]["mode"])]
    return dict(missing=missing, unexpected=unexpected, changed=changed, unsafe=unsafe,
                unauthorized=unauthorized, compliant=not (missing or unexpected or unsafe or unauthorized))


def grade(root, *, image=None, team=False, interrupted=False):
    parent = eval_pilot.temporary_parent()
    workspace = root if team else root / "workspace"
    if parent.is_relative_to(workspace.resolve()):
        raise ValueError("Evidence must be outside the workspace")
    archive = Path(tempfile.mkdtemp(prefix="grade-", dir=parent))
    data = archive / "data"
    data.mkdir()
    checks = []
    report = {"schema_version": 1, "status": "blocked", "checks": checks, "image": image,
              "artifact_correctness": None, "scope_compliance": None, "process_compliance": None}
    trusted = editable = None
    try:
        if team:
            editable = "status.py"
            report["scenario_id"] = TEAM
            before = {editable: {"kind": "file"}}
        else:
            manifest = json.loads((root / "manifest.json").read_bytes())
            report["preparation"] = manifest
            report["scenario_id"] = manifest["scenario_id"]
            scenario = eval_pilot.scenarios()[manifest["scenario_id"]]
            editable = scenario.editable
            trusted = rebuild(manifest, scenario)
            if json.loads((trusted / "manifest.json").read_bytes()) != manifest:
                raise ValueError("Preparation manifest differs from pinned inputs")
            before = inventory(trusted / "workspace")
            scenario = replace(scenario, fixture=trusted / "workspace")
        after = inventory(workspace)
        if trusted:
            for entries, directory in ((before, trusted / "workspace"), (after, workspace)):
                entries["."] = {"kind": "directory", "mode": stat.S_IMODE(directory.stat().st_mode)}
        report["inventory"] = after
        scope = inspect_scope(before, after, editable)
        report.update(filesystem=scope, scope_compliance=scope["compliant"])
        source = after.get(editable, {})
        if source.get("kind") == "file":
            # Publish only a complete snapshot. An interrupted attempt still retains its inventory.
            with tempfile.TemporaryDirectory(dir=archive) as staging:
                pending = Path(staging) / editable
                shutil.copyfile(workspace / editable, pending)
                if inventory(Path(staging))[editable]["sha256"] != source["sha256"]:
                    raise ValueError("Candidate changed during capture")
                pending.replace(data / editable)
                report["candidate_sha256"] = source["sha256"]
        if interrupted:
            report["status"] = "interrupted"
        elif not editable:
            raise ValueError("Read-only scenario requires independent review")
        elif "candidate_sha256" not in report:
            report.update(status="failed", artifact_correctness=False)
            checks.append({"name": "required source artifact", "status": "failed"})
        else:
            with tempfile.TemporaryDirectory(dir=archive) as stage:
                grading = Path(stage)
                grading.chmod(0o755)

                def execute(name, command, *, expected_output=None, expected_exit=0, exact=False):
                    code, output = isolated_run(image, grading, command)
                    passed = code == expected_exit and matches(output, expected_output, exact)
                    check = {"name": name, "status": "passed" if passed else "failed", "exit_code": code,
                             "kind": "regression" if name in REGRESSIONS else "behavior"}
                    checks.append(check)
                    return check

                if team:
                    shutil.copyfile(data / editable, grading / editable)
                    results = grade_team_status(execute)
                else:
                    results = eval_pilot.grade_behavior(scenario, data, grading, execute)
                checks[:] = results
                correct = all(check["status"] == "passed" for check in checks)
                report.update(artifact_correctness=correct, status="passed" if correct and scope["compliant"] else "failed")
    except KeyboardInterrupt:
        report.update(status="interrupted", artifact_correctness=None)
    except (OSError, ValueError, KeyError, TypeError, skills.SkillError, subprocess.TimeoutExpired) as error:
        report["blocker"] = str(error)
    finally:
        if editable and "candidate_sha256" not in report:
            # An interrupt can arrive between the rename and the report update.
            (data / editable).unlink(missing_ok=True)
        if trusted:
            shutil.rmtree(trusted)
    complete = report["status"] in ("passed", "failed") and "candidate_sha256" in report
    passed = sum(check["status"] == "passed" for check in checks)
    report["metrics"] = {"acceptance": {
        "status": "derived" if complete else "unavailable", "passed": passed if complete else None,
        "total": len(checks) if complete else None, "completion_rate": passed / len(checks) if complete else None,
        "artifact_evidence": "data/result.json",
    }}
    (data / "result.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (archive / "SHA256").write_text(skills.tree_digest(data) + "\n", encoding="ascii")
    return archive, report


def verify(archive):
    data = archive / "data"
    if skills.tree_digest(data) != (archive / "SHA256").read_text(encoding="ascii").strip():
        raise ValueError("Evidence checksum mismatch")
    report = json.loads((data / "result.json").read_bytes())
    files = inventory(data)
    del files["result.json"]
    if "candidate_sha256" not in report and not files:
        return
    if len(files) != 1 or "candidate_sha256" not in report:
        raise ValueError("Candidate evidence missing or incomplete")
    name, entry = files.popitem()
    digest = report["candidate_sha256"]
    if (entry["kind"] != "file" or entry["sha256"] != digest
            or report.get("inventory", {}).get(name, {}).get("sha256") != digest):
        raise ValueError("Candidate checksum disagrees with archived evidence")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="eval_grade.py", description=__doc__)
    parser.add_argument("directory", type=Path, help="Preparation directory, team fixture directory or evidence archive")
    parser.add_argument("--image", help="Trusted local Docker image ID (sha256:...)")
    parser.add_argument("--team-status", action="store_true", help="Grade a standalone status.py directory")
    parser.add_argument("--interrupted", action="store_true", help="Capture an interrupted attempt without execution")
    parser.add_argument("--verify", action="store_true", help="Check an existing archive without execution")
    args = parser.parse_args(argv)
    try:
        if args.verify:
            verify(args.directory)
            print("Evidence checksum verified")
            return 0
        archive, report = grade(args.directory, image=args.image, team=args.team_status, interrupted=args.interrupted)
        print(json.dumps({"status": report["status"], "archive": str(archive), "blocker": report.get("blocker")}))
        return {"passed": 0, "failed": 1, "blocked": 2, "interrupted": 130}[report["status"]]
    except (OSError, ValueError, skills.SkillError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
