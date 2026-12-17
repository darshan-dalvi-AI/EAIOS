"""SLA service credit for Aarogya Health Network, November 2026.

Master Services Agreement CL-AHN-MSA-2025, Schedule 2 (Gold tier):
monthly availability target 99.90%. Credit bands on the monthly fee:
  99.90% or higher      -> no credit
  99.50% to 99.89%      -> 10%
  99.00% to 99.49%      -> 20%
  below 99.00%          -> 25% (maximum)
Open this file in K-OS's Code app and press Run.
(Cobaltline Technologies is a fictional company created to demonstrate K-OS.)
"""
MONTHLY_FEE = 1_200_000            # rupees, before GST
DAYS_IN_MONTH = 30                 # November 2026
PLANNED_MAINTENANCE_MIN = 0        # nothing was notified 72 hours ahead
outages = [                        # (ticket, minutes of downtime)
    ("INC-2611-024", 220),         # 14 Nov 02:10-05:50, standby certificate expired
]

BANDS = [(99.90, 0), (99.50, 10), (99.00, 20), (0.00, 25)]


def rupees(x):
    """Indian digit grouping: 240000 -> Rs 2,40,000"""
    s = str(int(round(x)))
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return "Rs " + ",".join(groups + [tail])


minutes = DAYS_IN_MONTH * 24 * 60 - PLANNED_MAINTENANCE_MIN
down = sum(m for _, m in outages)
availability = (minutes - down) / minutes * 100
credit_pct = next(pct for floor, pct in BANDS if round(availability, 2) >= floor)
credit = MONTHLY_FEE * credit_pct / 100

print("Minutes in month    :", f"{minutes:,}")
print("Downtime (minutes)  :", down)
print(f"Availability        : {availability:.3f}%  (target 99.90%)")
print(f"Credit band         : {credit_pct}% of the monthly fee")
print("Service credit      :", rupees(credit))
print("December invoice    :", rupees(MONTHLY_FEE), "-", rupees(credit), "=", rupees(MONTHLY_FEE - credit), "+ GST")
