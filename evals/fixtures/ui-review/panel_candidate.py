"""Candidate renderer for the saved-searches panel."""

from html import escape


def render_panel(state: str, names: tuple[str, ...] = ()) -> str:
    if state == "error":
        body = ('<p role="status">Searches could not load.</p>'
                '<button type="submit" name="action" value="retry">Retry</button>')
    elif names:
        items = "".join(f"<li>{escape(name)}</li>" for name in names)
        body = f"<ul>{items}</ul>"
    else:
        body = '<p role="status">No saved searches.</p>'
    return f'<form method="post" aria-label="Saved searches">{body}</form>'
