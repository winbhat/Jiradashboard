import unittest
from urllib.parse import urlsplit, parse_qs
from config import Settings
from jira_service import normalize, JiraService, plain
from sample_data import DemoService
from dashboard_service import aggregate, filter_tickets
from email_template import followup_link


# UNIT TESTS: Verify business rules without real credentials, Jira access or email transmission.
class CoreTests(unittest.TestCase):
    """Verify aggregation, normalization, API pagination, visibility and mailto generation."""
    # Create a fresh synthetic dataset before each test to avoid state carried across tests.
    def setUp(self):
        """Initialize fresh test fixtures for each test."""
        self.rows = DemoService(Settings()).list_tickets()

    # Check consistency of all count dimensions, department filtering and the empty-data edge case.
    def test_metrics_and_filter(self):
        """Check count reconciliation and filtering on synthetic records."""
        m = aggregate(self.rows)
        self.assertEqual(m["total"], 12)
        self.assertEqual(m["total"], m["project"] + m["bau"])
        self.assertEqual(sum(v["count"] for v in m["statuses"]), 12)
        self.assertEqual(sum(v["total"] for v in m["departments"]), 12)
        self.assertEqual(len(filter_tickets(self.rows, department="Finance")), 3)
        self.assertEqual(aggregate([])["total"], 0)

    # Parse the generated URI and verify its scheme, recipient, subject and space for the requestor’s message.
    def test_mailto(self):
        """Check the recipient and content of a generated compose link."""
        url = urlsplit(followup_link(self.rows[0],"team@example.com"))
        self.assertEqual(url.scheme,"mailto")
        self.assertEqual(url.path,"team@example.com")
        parts = parse_qs(url.query)
        self.assertIn(self.rows[0]["key"],parts["subject"][0])
        self.assertIn("My query:",parts["body"][0])

    # Build a mock issue with three relationships, only one of which meets both allowlists.
    # Assert the department is normalized and the valid delivery link classifies the request as project-linked.
    def test_link_classification(self):
        """Verify only allowlisted delivery relationships affect classification."""
        settings = Settings(department_field="customfield_1", linked_projects=("TECH",), linked_types=("Relates",))
        issue = {"key":"REQ-1","fields":{"summary":"Sample","customfield_1":{"value":"Finance"},
                 "issuelinks":[{"type":{"name":"Relates"},"outwardIssue":{"key":"TECH-1"}},
                               {"type":{"name":"Blocks"},"outwardIssue":{"key":"TECH-2"}},
                               {"type":{"name":"Relates"},"outwardIssue":{"key":"OTHER-1"}}]}}
        t = normalize(issue,settings)
        self.assertEqual(t["department"],"Finance")
        self.assertEqual(t["request_type"],"Project linked")
        self.assertEqual([x["key"] for x in t["links"]],["TECH-1"])

    # Mock the HTTP request with public, internal and unidentified visibility.
    # Only explicit public=True may survive; no real API call is made.
    def test_public_comments_only(self):
        """Ensure comments not explicitly public are never returned."""
        s = JiraService(Settings())
        s.request = lambda *a, **k: {"isLastPage":True,"values":[
            {"public":True,"body":"public"},
            {"public":False,"body":"private"},
            {"body":"unknown"}]}
        self.assertEqual([x["body"] for x in s.public_comments("REQ-1")],["public"])

    # Simulate two search pages with a repeated issue. Verify the cursor is forwarded and the result is deduplicated.
    def test_page_token(self):
        """Verify search cursor forwarding and deduplication."""
        s = JiraService(Settings())
        calls = []
        # Capture a copy of the outgoing body before JiraService mutates it for the next page.
        def request(path, body=None, params=None):
            """Read JSON from an internal Jira API path; use POST only when a JSON search body is provided."""
            calls.append(dict(body))
            if len(calls)==1:
                return {"issues":[{"key":"REQ-1"}],"nextPageToken":"two","isLast":False}
            return {"issues":[{"key":"REQ-2"},{"key":"REQ-1"}],"isLast":True}
        s.request = request
        self.assertEqual(len(s.list_tickets()),2)
        self.assertEqual(calls[1]["nextPageToken"],"two")

    # Ensure a nested ADF paragraph becomes the plain text expected by HTML templates.
    def test_adf(self):
        """Verify plain-text extraction from a sample ADF document."""
        self.assertEqual(plain({"type":"doc","content":[{"type":"paragraph","content":[{"type":"text","text":"Hello"}]}]}),"Hello")


# Allow this file to be executed directly or discovered by unittest.
if __name__ == "__main__":
    unittest.main()
