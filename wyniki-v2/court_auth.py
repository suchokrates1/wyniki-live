"""Court and admin session headers, the same Bearer tokens the tablet and PWA send."""
from wyniki.services.api_auth import issue_admin_token, issue_court_token


def court_headers(court_id, extra=None):
    headers = dict(extra or {})
    headers["Authorization"] = f"Bearer {issue_court_token(str(court_id))}"
    return headers


def admin_headers(extra=None):
    headers = dict(extra or {})
    headers["Authorization"] = f"Bearer {issue_admin_token()}"
    return headers
