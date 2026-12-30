"""Flask entry point: use demo mode by default."""
# APPLICATION DEPENDENCIES: Standard-library modules handle UTC dates and pagination.
# Flask supplies the HTTP server interface, templates, request parameters, error responses and URL generation.
# The other imports are project modules; keep Jira, analytics and email logic outside the routes.
from datetime import datetime, timezone
from math import ceil
from flask import Flask, render_template, request, abort, url_for
from dotenv import load_dotenv
from config import Settings
from jira_service import JiraService, JiraError
from sample_data import DemoService
from dashboard_service import aggregate, filter_tickets, STATUS_COLORS
from email_template import followup_link


# APPLICATION FACTORY: Create an isolated Flask instance for each environment or test.
# settings and service can be injected by tests; normal startup reads the environment and chooses the data source.
# The returned object is WSGI-compatible, but this prototype is restricted to local review in live mode.
def create_app(settings=None, service=None):
    """Create and configure a Flask instance, with optional settings and service injection for tests."""
    # Load local .env values; existing environment variables take precedence by default.
    load_dotenv()
    settings = settings or Settings.from_env()
    # Fail early if configuration is invalid rather than starting with unsafe or incomplete live settings.
    settings.validate()
    app = Flask(__name__)
    # Limit accepted Host headers in live mode. This is a local safety measure, not user authentication.
    if settings.mode == "live":
        app.config["TRUSTED_HOSTS"] = ["localhost", "127.0.0.1", "::1"]
    # Both service implementations expose list_tickets(), current_user() and detail().
    # This allows the same Flask routes to work with sample records or Jira without duplicating UI logic.
    service = service or (DemoService(settings) if settings.mode == "demo" else JiraService(settings))
    # Make common template values available to every Jinja2 page without passing them separately each time.
    app.jinja_env.globals.update(status_colors=STATUS_COLORS, mode=settings.mode,
                                 team_email=settings.team_email)

    # REQUEST GUARD: Runs before every route. Protect the local-only live prototype from external use.
    # Forwarded headers also cause rejection; do not remove these checks before a production access policy is implemented.
    @app.before_request
    def local_only():
        """Reject non-local or forwarded live-mode browser requests with HTTP 403."""
        # This source is a local review prototype, not a company-wide SSO deployment.
        if settings.mode == "live" and (request.remote_addr not in {"127.0.0.1", "::1"} or
                any(request.headers.get(h) for h in ("Forwarded", "X-Forwarded-For", "X-Real-IP", "X-Forwarded-Host"))):
            abort(403)

    # RESPONSE GUARD: Adds security and privacy headers to successful and error responses.
    @app.after_request
    def headers(response):
        """Apply security and cache-control headers to every outgoing response."""
        # Prevent browsers/proxies from storing pages containing Jira records.
        response.headers["Cache-Control"] = "no-store"
        # Prevent MIME sniffing, framing and referrer leakage when users navigate away.
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        # Only load local assets; inline styles are allowed for chart proportions. Scripts are not required.
        # The policy also forbids framing and restricts form submission to this application.
        response.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self'; script-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        return response

    # JINJA FILTER: Used as value|date in HTML. ISO timestamps are reduced to YYYY-MM-DD.
    # An absent date is shown as a dash; no timezone conversion is performed here.
    @app.template_filter("date")
    def format_date(value):
        """Return the date part of a supplied ISO timestamp or a fallback dash."""
        return value[:10] if value else "—"

    # API ERROR HANDLER: An unavailable or incomplete Jira response is not a valid zero-ticket dashboard.
    # Render a human-readable page with HTTP 503 rather than silently showing incorrect totals.
    @app.errorhandler(JiraError)
    def jira_failure(exc):
        """Render a user-safe Jira error page and HTTP 503."""
        return render_template("error.html", headline="Jira data unavailable", message=str(exc)), 503

    # NOT FOUND HANDLER: Use a neutral message rather than disclosing whether a hidden issue exists.
    @app.errorhandler(404)
    def not_found(exc):
        """Render a neutral not-found page and HTTP 404."""
        return render_template("error.html", headline="Request not found", message="This issue is not in your outstanding request register or is not accessible."), 404

    # DASHBOARD ROUTE: GET /?view=mine&department=Finance&status=In+Progress is a typical request.
    # Load the list, select the view, filter, sort, aggregate, paginate and render HTML in that order.
    @app.get("/")
    def dashboard():
        """Read outstanding records, apply URL filters, compute charts and render one page of rows."""
        # Retrieve all outstanding records visible to the configured Jira account (or the synthetic demo).
        # No data is cached here: every navigation or refresh performs a new read in live mode.
        tickets = service.list_tickets()
        # Read query-string parameters; an unsupported view falls back to all visible records.
        view = request.args.get("view", "all")
        if view not in {"all", "mine", "project", "bau"}:
            view = "all"
        # My Requests identifies the reporter by stable Jira account ID, not display name.
        # In local live mode this is the configured API identity, not a separately authenticated browser user.
        if view == "mine":
            account = service.current_user()
            tickets = [t for t in tickets if account and t["reporter_id"] == account]
        # The Project and BAU navigation tabs use the normalized classification returned by the service.
        elif view in {"project", "bau"}:
            tickets = [t for t in tickets if t["request_type"] == ("Project linked" if view == "project" else "BAU")]
        # Read filters from the URL; empty strings mean no restriction.
        # The same filtered rows feed the charts and table so their totals stay consistent.
        filters = {k:request.args.get(k, "") for k in ("department","request_type","status","query")}
        # The options are generated from the current authorized view, not a second dataset.
        options = {k:sorted({t[k] for t in tickets}) for k in ("department","request_type","status")}
        rows = filter_tickets(tickets, **filters)
        # Map supported sort names to known row fields and direction; avoid accepting arbitrary field names.
        sort = request.args.get("sort","newest")
        keys = {"newest": ("created",True), "oldest": ("created",False),
                "age": ("age",True), "department": ("department",False), "status": ("status",False)}
        key, reverse = keys.get(sort, keys["newest"])
        rows.sort(key=lambda t:t[key], reverse=reverse)
        # Calculate KPIs from the entire filtered result, before slicing the table into pages.
        metrics = aggregate(rows)
        # Pagination is the UI layer (15 rows per page); separate from API pagination in jira_service.py.
        # Clamp invalid/out-of-range page numbers and always represent an empty result as one page.
        page = max(1,request.args.get("page",1,type=int))
        pages = max(1,ceil(len(rows)/15))
        page = min(page,pages)
        # Retain the selected view, filters and sort in Previous/Next URLs.
        args = dict(filters, view=view, sort=sort)
        # Render the Jinja template with only the requested table page plus overall metrics.
        # url_for() builds internal links; the email lambda generates a compose link for each row.
        # The refresh label reports the current UTC rendering time after Jira retrieval.
        return render_template("dashboard.html", rows=rows[(page-1)*15:page*15], metrics=metrics,
                               options=options, filters=filters, view=view, sort=sort, page=page, pages=pages,
                               previous=url_for("dashboard",**dict(args,page=page-1)),
                               following=url_for("dashboard",**dict(args,page=page+1)),
                               refreshed=datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC"),
                               mailto=lambda t:followup_link(t, settings.team_email))

    # DETAIL ROUTE: The dynamic key path parameter identifies an outstanding Jira ticket.
    # Look it up in the currently visible register instead of trusting arbitrary URL-supplied issue IDs.
    @app.get("/request/<key>")
    def detail(key):
        """Enrich and return one visible request; live mode reads authorized linked status and public comments."""
        # The generator stops at the first key match. No match results in HTTP 404.
        ticket = next((t for t in service.list_tickets() if t["key"] == key), None)
        if ticket is None:
            abort(404)
        # Fetch linked delivery status and optionally public Jira Service Management comments on demand.
        # Keeping these extra API calls on detail pages avoids loading every ticket’s comment history for the dashboard.
        ticket = service.detail(ticket)
        return render_template("detail.html", ticket=ticket,
                               mailto=followup_link(ticket, settings.team_email))

    # Return the configured application to the caller (server startup or test client).
    return app


# LOCAL ENTRY POINT: python app.py binds the development server to loopback with debug disabled.
# Do not expose it directly on a corporate network; review SSO and authorization before deployment.
if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000, debug=False)
