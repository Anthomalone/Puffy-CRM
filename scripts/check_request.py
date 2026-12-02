"""Print the eligibility result for one sample request, in plain words.

Usage: python scripts/check_request.py REQ-007
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from returndesk.data import load_orders, load_requests, request_date  # noqa: E402
from returndesk.rules import check_eligibility  # noqa: E402

LABEL = {"eligible": "ELIGIBLE", "not_yet_eligible": "NOT YET ELIGIBLE", "needs_human": "NEEDS A PERSON"}


def main(request_id):
    orders = load_orders()
    request = next((r for r in load_requests() if r["request_id"] == request_id), None)
    if request is None:
        sys.exit(f"No request called {request_id}")
    result = check_eligibility(orders.get(request["order_id"]), request_date(request))
    print(f"{request_id} (order {request['order_id']}, requested {request['request_date']})")
    print(f"Result: {LABEL[result.status]}")
    if result.earliest_date:
        print(f"Earliest date a return can be requested: {result.earliest_date.isoformat()}")
    for r in result.rules:
        print(f"  {r.rule}: {'pass' if r.passed else 'FAIL'} - {r.detail}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python scripts/check_request.py REQ-007")
    main(sys.argv[1])
