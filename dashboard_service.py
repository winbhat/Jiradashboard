"""Dashboard filters and aggregations; independent from Flask."""
from collections import Counter

# PRESENTATION CONSTANTS: Fixed status palette used by the table and donut chart.
# Statuses not listed receive a fallback colour for chart segments.
STATUS_COLORS = {"In Progress":"#8F7237", "Under Review":"#7A7A7A",
                 "On Hold":"#392E47", "Awaiting Requestor":"#212121",
                 "Submitted":"#A48E4C"}
# Cycle fallback colours for unexpected Jira workflow labels rather than failing.
EXTRA_COLORS = ["#6B6B6B", "#51445F", "#B6A16E", "#444444"]


# Pure function: return a new list of matching records without mutating the input.
# All non-empty filters must match. Keyword search covers issue key, summary and department.
# Exact department/type/status matching is intentional; search is case-insensitive.
def filter_tickets(tickets, department="", request_type="", status="", query=""):
    """Return only rows matching the supplied optional exact filters and keyword search."""
    # Normalize query text with casefold for Unicode-friendly case-insensitive matching.
    query = query.strip().casefold()
    return [t for t in tickets if
            (not department or t["department"] == department) and
            (not request_type or t["request_type"] == request_type) and
            (not status or t["status"] == status) and
            (not query or query in " ".join((t["key"], t["summary"], t["department"])).casefold())]


# Compute totals and chart data for the already-filtered rows, NOT only the visible paginated page.
# Returns plain dictionaries/lists that Jinja2 reads directly, independent of Flask or Jira.
def aggregate(tickets):
    """Return counts and chart geometry based on the complete filtered ticket collection."""
    total = len(tickets)
    # Count by status and by (department, request type) pair using Counter; absent categories read as zero.
    status_counts = Counter(t["status"] for t in tickets)
    dept_counts = Counter((t["department"], t["request_type"]) for t in tickets)
    statuses = []
    # Build a cumulative 0–100 percent range for each doughnut segment.
    offset = 0.0
    # Sort statuses by descending count, then alphabetically. No iteration occurs when total is zero.
    for i, (name, count) in enumerate(sorted(status_counts.items(), key=lambda x: (-x[1], x[0]))):
        # Convert each status quantity into a percentage of the overall filtered count.
        end = offset + count / total * 100
        # Include accessible count/label data alongside the colour and chart geometry.
        statuses.append({"name":name, "count":count,
                         "color":STATUS_COLORS.get(name, EXTRA_COLORS[i % len(EXTRA_COLORS)]),
                         "start":offset,"end":end})
        # Build a cumulative 0–100 percent range for each doughnut segment.
        offset = end
    # Generate CSS conic-gradient stop values using only internal colours and computed numeric values.
    # The template renders a neutral circle if this string is empty.
    donut = ", ".join(f'{v["color"]} {v["start"]:.4f}% {v["end"]:.4f}%' for v in statuses)
    # Build stacked project-versus-BAU bars by department, ordered alphabetically.
    departments = []
    for name in sorted({t["department"] for t in tickets}):
        # Project and BAU are the two canonical types assigned by jira_service.normalize().
        p, b = dept_counts[name, "Project linked"], dept_counts[name, "BAU"]
        departments.append({"name":name,"project":p,"bau":b,"total":p+b})
    # Scale every bar against the largest department so lengths can be compared accurately.
    # The empty dataset uses a denominator of 1, avoiding division by zero.
    max_dept = max((d["total"] for d in departments), default=1)
    for d in departments:
        d["project_pct"] = d["project"] / max_dept * 100
        d["bau_pct"] = d["bau"] / max_dept * 100
    # Provide all filtered summary figures plus the per-status and per-department chart data.
    # Awaiting requestor uses one exact workflow label; over30 means strictly more than 30 calendar days.
    return {"total":total,"project":sum(t["request_type"]=="Project linked" for t in tickets),
            "bau":sum(t["request_type"]=="BAU" for t in tickets),
            "awaiting":status_counts["Awaiting Requestor"],"over30":sum(t["age"]>30 for t in tickets),
            "statuses":statuses,"departments":departments,"donut":donut}
