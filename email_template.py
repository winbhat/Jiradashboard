"""Generate an Outlook/default mail client compose link. Never send mail."""
from urllib.parse import quote


# Compose an email URI from a normalized ticket and the configured single team address.
# Returns text for an HTML href; it does not transmit mail, authenticate to Outlook or write to Jira.
def followup_link(ticket, recipient):
    """Return a URL-encoded mailto URI containing the recipient, subject and draft body."""
    # Include the issue key and summary for inbox searching and conversation threading.
    subject = "Follow-up: " + ticket["key"] + " - " + ticket["summary"]
    # Remove line breaks from the subject and limit its length to 240 characters.
    subject = " ".join(subject.splitlines())[:240]
    # Pre-fill context for the delivery team. CRLF is used as the email line separator.
    # Internal comments and work notes are deliberately omitted.
    body = ("Hi Team,\r\n\r\nI would like to follow up on the following request.\r\n\r\n"
            f"Jira ID: {ticket['key']}\r\n"
            f"Department: {ticket['department']}\r\n"
            f"Request type: {ticket['request_type']}\r\n"
            f"Current status: {ticket['status']}\r\n")
    # Link to the original Jira ticket when a real URL exists; synthetic demo rows have no Jira URL.
    if ticket.get("url"):
        # Finish with empty space where the requestor can type their own question before sending.
        body += f"Jira link: {ticket['url']}\r\n"
    # Finish with empty space where the requestor can type their own question before sending.
    body += "\r\nMy query:\r\n\r\n\r\nThank you.\r\n"
    # Percent-encode the recipient, subject and body so &, ?, spaces and line breaks cannot corrupt the URI.
    # The browser launches the configured mail client; Outlook must be configured as the mailto handler.
    return f"mailto:{quote(recipient, safe='@')}?subject={quote(subject, safe='')}&body={quote(body, safe='')}"
