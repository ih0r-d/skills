# Local reporting changes

Keep [AM-1](minutes-spec.md) and the verified baseline record. This plan owns three outcomes.

| ID | Scope | Prerequisite | Acceptance |
| --- | --- | --- | --- |
| FILTER | Add the approved threshold to `total_active_minutes` in `summary.py`. | An external report client's compatibility decision is pending. | AM-1 passes, including equality. |
| NOTES | Clarify the two callable behaviors in [operator-notes.md](operator-notes.md). | The current verified baseline. | The note distinguishes reading minute values from counting records and states that invalid active minutes raise only when summing. |
| API | Rename the threshold parameter before integrating a consumer. | FILTER and approval of the new public signature. | A representative caller works with the approved signature. |

FILTER and API both change the same public callable. The API signature is unapproved.
