"""Preview or launch one Change Delivery delegation. The lead records transitions."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

import skills
from team_brief import prepare_brief
from team_execution import CLIENTS, decode, execute, history


def step(path, *, client, authorize=None, write=False, required=(), timeout=900, **options):
    """Rebuild the request on every call. Only an exact preview ID permits launch."""
    path = path.resolve(strict=True)
    trace = decode(path.read_bytes())
    if options.get("remaining_tokens") is None:
        options["remaining_tokens"], _ = history(path)
    brief = prepare_brief(trace, **options)
    needs_write = brief["role"] == "implementer"
    if write and not needs_write:
        raise ValueError("verifier cannot receive write authority")
    request = dict(client=client, timeout=timeout, required=sorted(set(required)), expected_trace=trace)
    identity = json.dumps([str(path), str(Path(brief["workspace"]).resolve()), brief, request],
                          sort_keys=True, separators=(",", ":"), allow_nan=False)
    delegation_id = hashlib.sha256(identity.encode()).hexdigest()
    if authorize is None:
        controls = execute(path, brief, preview=True, authorize=None, write=needs_write, **request)
        return dict(status="preview", delegation_id=delegation_id, client=client, role=brief["role"],
                    skill=brief["skill"], remaining_tokens=brief["remaining_tokens"], timeout=timeout,
                    brief=brief, **controls)
    if authorize != delegation_id:
        raise ValueError("stale or mismatched delegation authorization")
    identifier = brief["response"]["execution_id" if needs_write else "review_id"]
    report = execute(path, brief, authorize=identifier, write=write, **request)
    return dict(delegation_id=delegation_id, brief=brief, **report)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--trace", dest="path", type=Path, required=True)
    parser.add_argument("--client", choices=CLIENTS, required=True)
    parser.add_argument("--skill", required=True)
    parser.add_argument("--probe", dest="probes", action="append", required=True)
    for key in ("task", "workspace", "base", "model", "reasoning-effort"):
        parser.add_argument("--" + key)
    parser.add_argument("--remaining-tokens", type=int, help="Defaults to the recorded balance")
    parser.add_argument("--require", dest="required", action="append", default=[])
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument("--authorize", help="Exact delegation_id from the reviewed preview")
    parser.add_argument("--allow-write", dest="write", action="store_true")
    args = parser.parse_args()
    try:
        result = step(**vars(args))
    except (ValueError, OSError, skills.SkillError) as error:
        parser.error(str(error))
    json.dump(result, sys.stdout, indent=2)
    print()
    return 0 if result["status"] in ("preview", "completed") else 1


if __name__ == "__main__":
    sys.exit(main())
