"""Read-only Jira Cloud integration and normalized ticket records.

Only search, identity, linked status and explicitly public JSM comments
are read. No Jira writes are performed.
"""
# Use the Python standard library for HTTP, URI encoding and JSON. No extra HTTP client dependency.
# Base64 is the HTTP Basic credential representation, not encryption; validated HTTPS protects transport.
import base64
import json
from datetime import datetime, timezone
from urllib.parse import quote, urlencode
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, HTTPRedirectHandler


# Typed exception understood by the Flask error handler. The optional HTTP status lets detail loading
# distinguish inaccessible issues from service failures without exposing raw response bodies.
class JiraError(RuntimeError):
    """Sanitized integration error with optional HTTP status code."""
    def __init__(self, message, status=None):
        """Initialize this object with the supplied settings or error metadata."""
        super().__init__(message)
        self.status = status


# Block automatic HTTP redirects so credential-bearing requests are not forwarded to a redirected destination.
class NoRedirect(HTTPRedirectHandler):
    """HTTP handler that refuses redirects."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """Return None to prevent urllib from following the redirect."""
        return None


# NORMALIZATION HELPER: Convert common Jira field values and ADF comment text into plain strings.
# Recursion handles nested ADF nodes and lists; this is a text-only rendering, not full ADF formatting.
def plain(value):
    """Convert Jira text or Atlassian Document Format to plain text."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    # Multi-select fields may contain several values; join non-empty converted values for display.
    if isinstance(value, list):
        return ", ".join(filter(None, (plain(v) for v in value)))
    # Common Jira objects use value/name/displayName. ADF text uses text, with structural nodes below.
    if isinstance(value, dict):
        for key in ("text", "value", "name", "displayName"):
            if key in value:
                return plain(value[key])
        # Preserve explicit line breaks; paragraphs join text chunks without inserting artificial separators.
        if value.get("type") == "hardBreak":
            return "\n"
        content = value.get("content", [])
        sep = "" if value.get("type") in {"paragraph", "heading"} else "\n"
        return sep.join(plain(v) for v in content)
    return str(value)


# Calculate elapsed whole days in UTC from an ISO timestamp. Missing, invalid and future dates fall back to zero.
# The optional now argument allows deterministic tests; this metric is not a business-hours SLA calculation.
def days_open(created, now=None):
    """Return non-negative whole elapsed days from a creation timestamp."""
    if not created:
        return 0
    now = now or datetime.now(timezone.utc)
    try:
        dt = datetime.fromisoformat(created.replace("Z", "+00:00"))
        # Treat a naive Jira timestamp as UTC so subtraction from the aware current time is valid.
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0, (now - dt).days)
    except ValueError:
        return 0


# DELIVERY LINK RULES: A link is recognized only when both the target project and relationship are allowlisted.
# This avoids classifying unrelated links as delivery projects.
def delivery_links(fields, settings):
    """Only configured cross-project links are considered delivery links."""
    # Use a dictionary keyed by issue key so repeated relationships do not create duplicate linked tickets.
    result = {}
    # No explicit allowlists means no links are accepted as delivery links.
    if not settings.linked_projects or not settings.linked_types:
        return []
    # Jira may expose links in either direction. A single relationship type has a name and directional labels.
    for link in fields.get("issuelinks") or []:
        kind = link.get("type") or {}
        # Inspect inwardIssue and outwardIssue; either the type name or that direction’s label may match.
        for direction, label in (("outwardIssue", "outward"), ("inwardIssue", "inward")):
            issue = link.get(direction) or {}
            key = issue.get("key", "")
            # Extract the project prefix from a key such as TECH-341 and compare it with permitted projects.
            if not key or key.rsplit("-", 1)[0] not in settings.linked_projects:
                continue
            if (kind.get("name") not in settings.linked_types and
                    kind.get(label) not in settings.linked_types):
                continue
            # Record only the reference at dashboard time; retrieve actual linked status when opening details.
            result[key] = {"key": key, "status": "Not loaded"}
    return list(result.values())


# Convert a raw Jira issue into the same flat dictionary schema used by DemoService.
# This keeps templates and dashboard calculations independent of raw Jira response shapes.
def normalize(issue, settings):
    """Transform a raw Jira issue and configured fields into a normalized ticket record."""
    f = issue.get("fields") or {}
    links = delivery_links(f, settings)
    # An optional request type field is authoritative for recognized values; otherwise use recognized links.
    configured = plain(f.get(settings.request_type_field)).strip().casefold()
    # Explicit field takes precedence; otherwise delivery-link rules.
    if configured in {"bau", "business as usual"}:
        kind = "BAU"
    elif configured in {"project", "project linked", "project-linked"}:
        kind = "Project linked"
    elif links:
        kind = "Project linked"
    # Fallback for this branch when no earlier classification condition or parsing condition matched.
    else:
        kind = "BAU"
    # Canonical record: all displayed values are normalized; missing fields receive readable defaults.
    # The comments list starts empty to avoid fetching comments for every table row.
    # Only a separately approved field can fill public_notes; the generic Jira description/comments are not used.
    return {
        "key": issue["key"], "summary": plain(f.get("summary")) or "(No summary)",
        "department": plain(f.get(settings.department_field)) or "Unassigned",
        "status": plain(f.get("status")) or "Unknown",
        "request_type": kind, "reporter": plain(f.get("reporter")) or "Unknown",
        "reporter_id": (f.get("reporter") or {}).get("accountId", ""),
        "assignee": plain(f.get("assignee")) or "Unassigned",
        "created": f.get("created") or "", "updated": f.get("updated") or "",
        "age": days_open(f.get("created")),
        "links": links,
        "public_notes": plain(f.get(settings.public_notes_field)) if settings.public_notes_field else "",
        "url": settings.jira_url + "/browse/" + quote(issue["key"], safe=""),
        "comments": [],
    }


# LIVE DATA SERVICE: Uses the configured local reviewer’s own Jira credentials.
# This does not authenticate browser users. A shared production service needs a reviewed per-user access model.
class JiraService:
    """Read Jira Cloud data using configured credentials; never modify a Jira record."""
    def __init__(self, settings):
        """Initialize this object with the supplied settings or error metadata."""
        self.settings = settings
        # The HTTP opener refuses redirects; standard HTTPS certificate verification remains enabled.
        self.opener = build_opener(NoRedirect())
        # Prepare the authorization header once per service instance; never render or log it.
        auth = f"{settings.jira_email}:{settings.jira_token}".encode()
        self.headers = {"Authorization": "Basic " + base64.b64encode(auth).decode(),
                        "Accept": "application/json", "Content-Type": "application/json"}

    # LOW-LEVEL READ HELPER: Build the validated site URL with an internally supplied API path.
    # A JSON body selects POST (enhanced search only); otherwise use GET. No Jira write endpoints are called.
    def request(self, path, body=None, params=None):
        """Read JSON from an internal Jira API path; use POST only when a JSON search body is provided."""
        url = self.settings.jira_url + path
        # Encode query parameters safely instead of directly concatenating user-provided strings.
        if params:
            url += "?" + urlencode(params)
        # Set JSON body, headers and method. The connection must target the configured Jira Cloud host.
        req = Request(url, data=json.dumps(body).encode() if body is not None else None,
                      headers=self.headers, method="POST" if body is not None else "GET")
        try:
            # Apply a 20-second timeout and automatically close the response when JSON reading completes.
            with self.opener.open(req, timeout=20) as response:
                return json.load(response)
        # Return a sanitized diagnostic with HTTP status, not Jira response contents or credentials.
        except HTTPError as exc:
            raise JiraError(f"Jira returned HTTP {exc.code}. Check permissions, configuration or rate limits.", exc.code) from None
        # Network errors, timeouts and invalid JSON are converted to a consistent application error.
        except (URLError, TimeoutError, ValueError):
            raise JiraError("Jira could not be reached or returned invalid data.") from None

    # OUTSTANDING SEARCH: Fetch only requested fields from the configured request project.
    # Exclude completed status-category issues and request descending creation order.
    # This API pagination is independent of the dashboard table’s 15-row display pagination.
    def list_tickets(self):
        """Return normalized outstanding ticket records for the selected data source."""
        s = self.settings
        fields = ["summary", "status", "reporter", "assignee", "created", "updated", "issuelinks"]
        # Request only configured custom fields in addition to the needed standard fields.
        fields += [v for v in (s.department_field, s.request_type_field, s.public_notes_field) if v]
        # Use the Cloud enhanced search endpoint’s request body. Deduplicate requested field IDs while keeping order.
        body = {"jql": f'project = "{s.project}" AND statusCategory != Done ORDER BY created DESC',
                "fields": list(dict.fromkeys(fields)), "maxResults": 100}
        # Deduplicate returned issues and guard against repeated pagination tokens.
        by_key, seen_tokens = {}, set()
        # Safety limit: at most 500 pages per operation; incomplete results raise an error instead of being displayed as complete.
        for _ in range(500):
            # Fetch the next page; nextPageToken is inserted into the body after the first page.
            page = self.request("/rest/api/3/search/jql", body=body)
            # Normalize each item immediately. Store by original request key to avoid double counting.
            for issue in page.get("issues", []):
                by_key[issue["key"]] = normalize(issue, s)
            # Stop when Jira explicitly marks the final page or returns no token without an explicit incomplete flag.
            token = page.get("nextPageToken")
            if page.get("isLast") is True or (not token and page.get("isLast") is not False):
                return list(by_key.values())
            # A missing/repeated token with a non-final page suggests incomplete pagination; fail closed.
            if not token or token in seen_tokens:
                raise JiraError("Jira pagination was incomplete; dashboard totals withheld.")
            seen_tokens.add(token)
            # Advance the search cursor; do not calculate a numerical offset for this endpoint.
            body["nextPageToken"] = token
        raise JiraError("Jira search exceeded the page safety limit.")

    # Get the stable account ID associated with the API credentials for the My Requests view.
    def current_user(self):
        """Return the account identifier associated with the selected data source."""
        return self.request("/rest/api/3/myself").get("accountId") or ""

    # DETAIL ENRICHMENT: Copy the normalized ticket before replacing links/comments for display.
    def detail(self, ticket):
        """Enrich and return one visible request; live mode reads authorized linked status and public comments."""
        ticket = dict(ticket)
        result = []
        # Perform a separate status-only read for each configured linked issue. Do not fetch its description or comments.
        for link in ticket["links"]:
            key = link["key"]
            try:
                issue = self.request("/rest/api/3/issue/" + quote(key, safe=""),
                                     params={"fields": "status"})
                result.append({"key": key, "status": plain(issue["fields"].get("status")) or "Unknown"})
            # Distinguish permission/not-found responses from other failures; unexpected failures propagate.
            except JiraError as exc:
                if exc.status not in {403, 404}:
                    raise
                # Do not expose inaccessible linked ticket references.
        ticket["links"] = result
        # JSM comments are fetched only if enabled; ordinary Jira issue comments are intentionally excluded.
        if self.settings.jsm_comments:
            ticket["comments"] = self.public_comments(ticket["key"])
        return ticket

    # PUBLIC COMMENT PAGINATION: Jira Service Management uses start/limit offsets for request comments.
    # Request public=true/internal=false, then independently verify each returned visibility flag.
    def public_comments(self, key):
        """Retrieve explicitly public service-request comments, sorted newest first."""
        path = "/rest/servicedeskapi/request/" + quote(key, safe="") + "/comment"
        # Collect visible comments and maintain the offset across all returned records, not only public records.
        result, start = [], 0
        # Safety limit: at most 500 pages per operation; incomplete results raise an error instead of being displayed as complete.
        for _ in range(500):
            try:
                page = self.request(path, params={"start": start, "limit": 50, "public": "true", "internal": "false"})
            # Distinguish permission/not-found responses from other failures; unexpected failures propagate.
            except JiraError as exc:
                if exc.status in {403, 404}:
                    return []
                raise
            # Check every comment. A missing or ambiguous public flag is treated as non-public.
            values = page.get("values", [])
            for comment in values:
                # Missing or ambiguous visibility fails closed.
                if comment.get("public") is True:
                    # Extract a display author, ISO timestamp and plain-text body for the template.
                    created = comment.get("created") or {}
                    result.append({"author": plain(comment.get("author")) or "Jira user",
                                   "date": created.get("iso8601", "") if isinstance(created, dict) else str(created),
                                   "body": plain(comment.get("body"))})
            # Return most recent comments first once the final page is reached.
            if page.get("isLastPage") is True or (not values and page.get("isLastPage") is not False):
                return sorted(result, key=lambda x: x["date"], reverse=True)
            # An empty non-final page is incomplete pagination; avoid silently reporting a partial history.
            if not values:
                raise JiraError("Jira comment pagination was incomplete.")
            # Advance using the total page length, including excluded internal comments.
            start += len(values)
        raise JiraError("Jira comments exceeded the page safety limit.")
