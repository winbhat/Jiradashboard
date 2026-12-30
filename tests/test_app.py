import unittest
from app import create_app
from config import Settings


# INTEGRATION-STYLE ROUTE TESTS: Flask’s test client exercises the application without a network server.
class FlaskTests(unittest.TestCase):
    """Verify dashboard and request-detail routes using synthetic data."""
    # Construct a new app in demo mode and obtain its in-process HTTP test client.
    def setUp(self):
        """Initialize fresh test fixtures for each test."""
        self.client = create_app(Settings()).test_client()

    # Expect a rendered dashboard, correct count, generated email links and no-store privacy header.
    def test_dashboard(self):
        """Verify successful rendering and privacy headers."""
        r = self.client.get("/")
        self.assertEqual(r.status_code,200)
        self.assertIn(b"12 outstanding requests",r.data)
        self.assertIn(b"mailto:",r.data)
        self.assertEqual(r.headers["Cache-Control"],"no-store")

    # Confirm the server-side Finance filter changes totals and excludes unrelated records.
    def test_filter(self):
        """Verify department filtering in the HTML response."""
        r = self.client.get("/?department=Finance")
        self.assertIn(b"3 outstanding requests",r.data)
        self.assertNotIn(b"Access management enhancement",r.data)

    # The default synthetic identity is Finance; its reporter ID should match three sample rows.
    def test_mine(self):
        """Verify demo reporter filtering."""
        self.assertIn(b"3 outstanding requests",self.client.get("/?view=mine").data)

    # Verify a linked key and work note render, and a missing issue returns HTTP 404.
    def test_detail(self):
        """Verify linked delivery details and the not-found route."""
        r = self.client.get("/request/REQ-1241")
        self.assertIn(b"TECH-341",r.data)
        self.assertIn(b"Initial testing is pending",r.data)
        self.assertEqual(self.client.get("/request/REQ-NOTFOUND").status_code,404)


# Allow direct execution as well as unittest discovery.
if __name__ == "__main__":
    unittest.main()
