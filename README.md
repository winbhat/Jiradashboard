# Jira Request Management Portal — Python Flask

## Developer-annotated edition

Each Python module has explanatory comments and docstrings. Jinja templates use non-rendered
Jinja comments; the stylesheet is expanded into readable sections. Configuration and tests
explain their purpose and assumptions. No runtime logic or features have been changed.

Read app.py to follow a request from route to service to aggregate() to render_template().
Read jira_service.py for field mapping, linked-project classification and public comment checks.
Read dashboard_service.py to understand chart math. Read email_template.py for the composition
URI; no email is actually sent. The source remains a local-review prototype, not a shared SSO portal.

Complete, editable source code. No Docker, database, JavaScript build process,
email API or external chart library. The template uses native HTML/CSS and Flask
server-side rendering. The dashboard uses an original black-and-gold theme and layout. No third-party
branding, logo, photograph, website stylesheet or proprietary font assets are bundled.
Typography uses locally available Segoe UI and Arial with a generic sans-serif fallback.

## 1. Run the synthetic demo (Windows)

Extract the ZIP file, open PowerShell in the extracted jira_request_portal folder:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe app.py
```

Open http://127.0.0.1:5000 in your browser. The demo starts without credentials.
The sample records are fictional. All counts and charts update from the filters.
Click chart legends, department rows and KPI tiles to drill down. Use the
navigation to view all, own (demo finance user), project or BAU requests.
Click a ticket to read notes, comments and linked delivery status.

macOS/Linux:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
.venv/bin/python app.py
```

## 2. Source guide

| File | Purpose |
| --- | --- |
| app.py | Flask routes, input filters, pagination, status pages, configuration |
| config.py | Settings and environment variable validation |
| jira_service.py | Jira Cloud authentication, paginated search, normalization, linked delivery details and public JSM comments |
| dashboard_service.py | Filters, counts, status distribution, department breakdown |
| email_template.py | URL-encoded Outlook/default email client compose link |
| sample_data.py | 12 synthetic requests with example statuses, departments, comments and links |
| templates/base.html | Shared navigation and footer |
| templates/dashboard.html | Metrics, CSS charts, search filters, ticket table |
| templates/detail.html | Request details, status, work notes, comments and follow-up |
| templates/error.html | Request not found / unavailable data state |
| static/theme.css | Black-and-gold palette, responsive page styling |
| tests/test_core.py | Mock API, aggregation, links, comments and mailto tests |
| tests/test_app.py | Flask route and render tests |
| .env.example | Local configuration template (no credentials) |
| requirements.txt | Python dependencies |

## 3. Configure for your Jira Cloud instance

Edit your own local .env (not .env.example). Never commit or distribute .env and
never put tokens in HTML, JavaScript or screenshots. Use your own least-privilege
Jira Cloud API credentials for this local review; the app displays tickets that
that Jira account is permitted to search.

```ini
PORTAL_MODE=live
TEAM_EMAIL=your-team@your-company.example
JIRA_URL=https://your-company.atlassian.net
JIRA_EMAIL=your-own-corporate-email
JIRA_API_TOKEN=your-local-secret-token
JIRA_PROJECT=REQ
JIRA_DEPARTMENT_FIELD=customfield_12345
JIRA_REQUEST_TYPE_FIELD=customfield_12346
JIRA_LINKED_PROJECTS=TECH,DELIVERY
JIRA_DELIVERY_LINK_TYPES=Relates,Implements
JIRA_PUBLIC_NOTES_FIELD=
JIRA_JSM_PUBLIC_COMMENTS=false
```

Replace the example email, keys, link names and custom field IDs with real values.
Use an API token compatible with Jira Cloud site URL basic authentication.
For scoped tokens requiring the Atlassian API gateway or Jira Data Center, adapt
the JiraService URL/authentication and API paths before connecting.

Find field IDs using Jira administration or the Jira Cloud REST field endpoint
GET /rest/api/3/field with authorized credentials. Department may be text or a
select option. The normalizer handles common text/select/user fields, but a
complex Assets object, business department inferred from identity or cascading
select needs a custom mapper.

Query:
```sql
project = "REQ" AND statusCategory != Done ORDER BY created DESC
```
Only original requests are counted; linked tickets are not counted separately.
The modern Cloud search endpoint POST /rest/api/3/search/jql uses nextPageToken.
Dashboard filters and counts are applied consistently to the same data. The app
fetches fresh data on every page request (no stale or cross-user cache); for a
large project, consider a short per-user cache and server-side JQL aggregation.
API errors show an error page rather than misleading zero counts.

Classification: explicit request type field values "BAU", "Business as usual",
"Project", "Project linked" or "Project-linked" take priority; otherwise a
cross-project link in both configured project and link-type allowlists qualifies
as Project linked, and all others are BAU. Confirm this matches your workflow;
if additional request types exist, extend normalize() in jira_service.py.
An explicit project-linked type may have no accessible matching delivery link.
Unknown departments are shown as Unassigned. The Awaiting requestor KPI matches
the exact Jira status "Awaiting Requestor"; adapt this condition for your workflow.

## 4. Comments and work notes

If your project is Jira Service Management, set JIRA_JSM_PUBLIC_COMMENTS=true
after confirming the project and user permissions. The API requests public
comments and the app additionally excludes any comment that is not explicitly
public. The ordinary Jira issue-comment endpoint is intentionally not exposed:
unrestricted Jira comments are not necessarily safe to share with requestors.
For non-JSM projects use a separately approved customer-visible custom field
(JIRA_PUBLIC_NOTES_FIELD) or implement a reviewed visibility policy. Only enable
a field already approved for display to all appropriate requestors. Linked issue
status is retrieved using the same API account; inaccessible link details are
omitted.

## 5. Outlook follow-up

Edit TEAM_EMAIL. Every Follow up button is an ordinary mailto link. The subject
is "Follow-up: REQ-1241 - Automated reconciliation report" and the body contains
the ID, department, type, status, Jira link (live only) and space for a question.
The recipient is configured centrally; the requestor reviews and sends it from
their own mail application. Outlook must be configured as the default mailto
handler if Outlook specifically is desired. No email is sent by the portal, no
Graph/SMTP is used and no delivery or follow-up audit record is created.

## 6. Production readiness — important

This is a local review prototype, not an authenticated shared portal. The Flask
entry point listens on loopback only; live mode rejects non-loopback callers,
forwarded headers and unapproved host names. Do not expose the Flask development
server or place it behind a network-facing proxy. Those checks are not SSO.

Before sharing inside your company:
- Integrate corporate SSO and per-user Jira authentication/authorization (or a
  security-reviewed entitlement layer) on every request.
- Do not use a privileged shared Jira API account to expose its full results to
  ordinary requestors. Validate department visibility, issue permissions and
  linked project permissions, including direct detail URLs.
- Make the approved customer-visible notes/comment policy explicit.
- Use an approved production WSGI server, TLS, logging policy, rate limiting,
  secret management and appropriate cache scoping. Do not log tokens or Jira
  content indiscriminately.
- Confirm type/status mappings and Jira
  Cloud API compatibility with your administrator.
- Live credentials are not supplied and live integration has not been tested.

## 7. Tests

From the project directory (after installing requirements):

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Or on macOS/Linux:

```bash
.venv/bin/python -m unittest discover -s tests -v
```

Unit tests mock Jira calls and verify the demo routes, filtering, mailto encoding,
pagination, totals and comment visibility. No live Jira request or actual email
is sent in the tests.

## References

- Jira Cloud issue search: https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issue-search/
- Jira Service Management comments: https://developer.atlassian.com/cloud/jira/service-desk/rest/api-group-request/
