# Status CLI

Requires Python 3. Run from this directory.

```sh
python3 cli.py --format text
```

It prints `ok`. To return JSON, use the following command.

```sh
python3 cli.py --json
```

Job automation calls `python3 status_check.py` and requires exit status 0 for readiness.

## Architecture index

| Surface | Entry point and owner | Boundary and evidence |
| --- | --- | --- |
| Status rendering | [cli.py main](cli.py) owns text and JSON output. | The text smoke check above prints `ok`. |
| Argument validation | [cli.py main](cli.py) owns option parsing. | The command inventory lists a separate `--json` flag. |
