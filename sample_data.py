"""Synthetic demo records. No real business information."""
from datetime import datetime, timedelta, timezone

# DEMO DATA: Each tuple contains (summary, department, type, status, age in days, linked key,
# linked status, work note). An empty linked key denotes no delivery ticket. All entries are fictional.
ROWS = [
    ("Automated reconciliation report", "Finance", "Project linked", "In Progress", 12, "TECH-341", "Development", "Development is underway. Initial testing is pending."),
    ("Update onboarding workflow", "Operations", "BAU", "Under Review", 5, "", "", "Requirements are being reviewed."),
    ("Access management enhancement", "IT", "Project linked", "On Hold", 24, "TECH-352", "Blocked", "Awaiting confirmation of a dependency."),
    ("Monthly reporting changes", "Risk", "BAU", "In Progress", 8, "", "", "Report changes are being implemented."),
    ("Client data extract", "Operations", "BAU", "Awaiting Requestor", 4, "", "", "Additional field requirements are needed."),
    ("Regulatory reporting update", "Compliance", "Project linked", "Submitted", 2, "TECH-370", "To Do", "Awaiting initial assessment."),
    ("Invoice approval automation", "Finance", "Project linked", "In Progress", 41, "TECH-381", "Testing", "User acceptance testing is in preparation."),
    ("Refresh month-end checklist", "Finance", "BAU", "Under Review", 16, "", "", "Proposed checklist is under review."),
    ("New risk dashboard fields", "Risk", "BAU", "Submitted", 3, "", "", "Request received."),
    ("Customer address validation", "Operations", "Project linked", "In Progress", 32, "TECH-395", "Development", "Validation rules have been agreed."),
    ("Update access request form", "IT", "BAU", "Awaiting Requestor", 9, "", "", "Please confirm the affected teams."),
    ("Compliance export refinement", "Compliance", "BAU", "On Hold", 35, "", "", "Awaiting policy clarification."),
]

# Implements the same service contract as JiraService so the UI requires no special-case routes.
# The demo is also the deterministic source of sample counts for the tests.
class DemoService:
    """Provide synthetic normalized ticket records without accessing Jira."""
    # Keep the provided settings so My Requests can use the configured synthetic identity.
    def __init__(self, settings):
        """Initialize this object with the supplied settings or error metadata."""
        self.settings = settings

    # Return a fictional account ID (demo-finance by default); no actual authentication takes place.
    def current_user(self):
        """Return the account identifier associated with the selected data source."""
        return self.settings.demo_user

    # Create normalized demo records at request time. Dates are relative to the current UTC date
    # so the example ages remain meaningful whenever the portal is opened.
    def list_tickets(self):
        """Return normalized outstanding ticket records for the selected data source."""
        now = datetime.now(timezone.utc)
        result = []
        for i, (name, dept, kind, status, age, link, delivery, note) in enumerate(ROWS):
            # Derive creation from age and vary the latest-update time without making it earlier than creation.
            date = (now - timedelta(days=age)).isoformat()
            updated = (now - timedelta(days=min(age, i % 9))).isoformat()
            # Use the exact dictionary fields expected by dashboard_service and the Jinja templates.
            # The empty url prevents navigation to fabricated Jira issues; comments and notes are synthetic.
            result.append({
                "key": f"REQ-{1241+i}", "summary": name, "department": dept,
                "request_type": kind, "status": status, "age": age,
                "reporter": dept + " requestor", "reporter_id": "demo-" + dept.lower(),
                "assignee": "Business Delivery Team", "created": date, "updated": updated,
                "links": [{"key": link, "status": delivery}] if link else [],
                "public_notes": note, "url": "",
                "comments": [{"author":"Delivery Team","date":updated,"body":note},
                             {"author":dept+" requestor","date":date,"body":"Request submitted for assessment."}],
            })
        return result

    # Demo details already contain links and comments; no additional network read is necessary.
    def detail(self, ticket):
        """Enrich and return one visible request; live mode reads authorized linked status and public comments."""
        return ticket
