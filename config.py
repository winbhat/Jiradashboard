"""Portal configuration. Secrets are read from environment variables."""
import os
import re
# Settings is immutable after creation (frozen dataclass), reducing accidental runtime configuration changes.
from dataclasses import dataclass
from urllib.parse import urlsplit

# DEFAULTS: Demo mode needs no real credentials. Live-only values are intentionally blank or placeholders.
# Each customfield_N value must be mapped to the relevant field in your Jira instance.
# The linked project/type tuples are allowlists used by the delivery classification logic.
@dataclass(frozen=True)
class Settings:
    """Immutable application configuration loaded from environment variables."""
    # Runtime mode determines whether the app calls Jira or the synthetic data service.
    mode: str = "demo"
    # Jira site base address and credentials. Do not log or transmit the token to the browser.
    jira_url: str = ""
    jira_email: str = ""
    jira_token: str = ""
    project: str = "REQ"
    # Field IDs are instance-specific. A blank optional request type uses link-based classification.
    # Only an explicitly approved requestor-visible work note field may be configured.
    department_field: str = ""
    request_type_field: str = ""
    public_notes_field: str = ""
    # Recognize only designated delivery project keys and configured link relationship names.
    linked_projects: tuple = ()
    linked_types: tuple = ()
    # The centrally configured follow-up recipient; default is an intentionally non-real demo address.
    team_email: str = "request-team@example.com"
    # Jira Service Management public-comments endpoint is opt-in. Ordinary issue comments are not exposed.
    jsm_comments: bool = False
    demo_user: str = "demo-finance"

    # Load environment overrides into one typed Settings object; .env is loaded from app.py.
    @classmethod
    def from_env(cls):
        """Read environment settings, normalize values and validate the resulting Settings instance."""
        # Trim accidental whitespace in environment values and provide a safe default.
        def get(name, default=""):
            """Return a stripped environment variable or its supplied default."""
            return os.getenv(name, default).strip()
        # Parse comma-separated project keys and relationship types, ignoring empty entries.
        def items(name):
            """Split a comma-separated environment variable into a tuple of non-empty values."""
            return tuple(x.strip() for x in get(name).split(",") if x.strip())
        # Normalize mode and project keys; leave link names case-sensitive to match Jira configuration.
        # Convert the JSM flag to a boolean only when the value is explicitly true.
        s = cls(
            mode=get("PORTAL_MODE", "demo").lower(),
            jira_url=get("JIRA_URL").rstrip("/"),
            jira_email=get("JIRA_EMAIL"), jira_token=get("JIRA_API_TOKEN"),
            project=get("JIRA_PROJECT", "REQ").upper(),
            department_field=get("JIRA_DEPARTMENT_FIELD"),
            request_type_field=get("JIRA_REQUEST_TYPE_FIELD"),
            public_notes_field=get("JIRA_PUBLIC_NOTES_FIELD"),
            linked_projects=tuple(x.upper() for x in items("JIRA_LINKED_PROJECTS")),
            linked_types=items("JIRA_DELIVERY_LINK_TYPES"),
            team_email=get("TEAM_EMAIL", "request-team@example.com"),
            jsm_comments=get("JIRA_JSM_PUBLIC_COMMENTS").lower() == "true",
        )
        s.validate()
        return s

    # VALIDATION: Reject malformed or incomplete settings before a service is constructed.
    # This is intentionally conservative: live mode supports a direct HTTPS Jira Cloud site URL.
    def validate(self):
        """Check mode, allowed identifiers, recipient and live-only connection requirements."""
        # Restrict runtime mode to the implemented choices.
        if self.mode not in {"demo", "live"}:
            raise ValueError("PORTAL_MODE must be demo or live.")
        # Restrict project keys to simple characters so they are safe to interpolate into the fixed JQL query.
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", self.project):
            raise ValueError("Invalid Jira project key.")
        # Apply the same conservative key format to linked delivery project identifiers.
        for p in self.linked_projects:
            # Restrict project keys to simple characters so they are safe to interpolate into the fixed JQL query.
            if not re.fullmatch(r"[A-Z][A-Z0-9_]*", p):
                raise ValueError("Invalid linked project key.")
        # Accept only Jira custom field identifiers for configurable metadata/work notes.
        for field in (self.department_field, self.request_type_field, self.public_notes_field):
            if field and not re.fullmatch(r"customfield_\d+", field):
                raise ValueError("Custom field IDs must look like customfield_12345.")
        # Require one simple recipient address; no list of recipients or mailto parameters.
        if not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", self.team_email):
            raise ValueError("TEAM_EMAIL must be one valid email address.")
        # In demo mode no network setup is needed. Live mode must satisfy the additional requirements.
        if self.mode == "live":
            # Reject non-HTTPS, non-Cloud, credential-bearing or path/query/fragment URLs.
            # This reduces accidental connections to the wrong host or inclusion of secrets in URLs.
            u = urlsplit(self.jira_url)
            if (u.scheme != "https" or not u.hostname or
                not u.hostname.endswith(".atlassian.net") or u.username or
                u.password or u.path or u.query or u.fragment or u.port):
                raise ValueError("Use an HTTPS Jira Cloud site URL, e.g. https://company.atlassian.net.")
            # Require credentials and a mapped department field before any live search.
            if not (self.jira_email and self.jira_token and self.department_field):
                raise ValueError("Live mode requires Jira email, API token and department field.")
            # Require replacement of the demo recipient before live use.
            if self.team_email.endswith("@example.com"):
                raise ValueError("Set the actual team email before using live mode.")
