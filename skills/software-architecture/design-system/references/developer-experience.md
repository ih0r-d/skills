# Developer Experience Design

Identify developer audiences, their first successful task, recurring tasks, and likely failure
points. Use the project's supported ecosystem conventions and one reproducible example per changed
journey. Choose only the surfaces in scope.

| Surface           | Design concerns                                                                                                                                      | Observable check                                                                                                                                                     |
| ----------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| API               | Discoverable authentication, understandable errors, examples, and a reliable upgrade path.                                                           | A new consumer can authenticate, complete a request, and recover from a representative error.                                                                        |
| CLI               | Discoverable help, safe defaults, exit statuses, useful diagnostics on stderr, stable machine-readable stdout when promised, and noninteractive use. | Check help, success and failure outputs, and a scripted invocation in a supported shell.                                                                             |
| SDK or library    | Idiomatic types, predictable lifecycles and error handling, dependency footprint, version support, and compatibility across upgrades.                | Install, import and complete a minimal task in a clean supported environment. Exercise a representative failure and an existing consumer when compatibility matters. |
| Local development | Prerequisites, repeatable setup, documented build/run/test commands, and actionable diagnostics.                                                     | Follow the quick start from a clean checkout with the stated prerequisites.                                                                                          |

Record the supported environment, expected result, and any setup or upgrade limitation. For HTTP or
event semantics, use the separate API contract guidance when needed.

For a CLI format option, link the criterion to the documented invocation and the two observable
outcomes. A supported value exits zero with the agreed stdout. An unsupported value exits nonzero
with a diagnostic on stderr and no result on stdout. Carry those checks into the existing plan or
review when relevant. API-only and CLI-only work can use their public interfaces directly.
