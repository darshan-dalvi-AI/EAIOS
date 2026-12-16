"""Late-delivery penalty for Orion Motors, October 2026.

Supply Agreement KFC-ORN-SA-2025, clause 7.2:
0.5% of each late PO's value for every day late, capped at 5% of the total
value of POs due that month. Open this file in K-OS's Code app and press Run.
(Kestrel Forge is a fictional company created to demonstrate K-OS.)
"""
RATE_PER_DAY = 0.005
CAP_SHARE = 0.05

# PO number, value in rupees, days late (from 13_Sales_Orders_Jul-Nov_2026.csv)
october_pos = [
    ("PO-ORN-1039", 2_220_000, 0), ("PO-ORN-1040", 1_116_000, 0), ("PO-ORN-1042", 1_850_000, 4),
    ("PO-ORN-1044",   992_000, 0), ("PO-ORN-1045", 1_295_000, 0), ("PO-ORN-1047", 1_240_000, 2),
    ("PO-ORN-1048", 1_665_000, 0), ("PO-ORN-1049", 1_110_000, 0), ("PO-ORN-1051",   925_000, 6),
    ("PO-ORN-1052",   868_000, 0), ("PO-ORN-1053", 1_116_000, 0), ("PO-ORN-1055", 1_480_000, 0),
]

def rupees(x):
    """Indian grouping: 1234567 -> 12,34,567"""
    s = str(int(round(x)))
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:]); head = head[:-2]
    if head:
        groups.insert(0, head)
    return "Rs " + ",".join(groups + [tail]) if groups else "Rs " + tail

total_value = sum(v for _, v, _ in october_pos)
cap = total_value * CAP_SHARE
print(f"{'PO':<13}{'Value':>16}{'Days late':>11}{'Penalty':>14}")
penalty = 0
for po, value, days in october_pos:
    if days:
        p = value * RATE_PER_DAY * days
        penalty += p
        print(f"{po:<13}{rupees(value):>16}{days:>11}{rupees(p):>14}")
print()
print("POs due in October:", len(october_pos), "| late:", sum(1 for *_, d in october_pos if d))
print("On-time delivery:", f"{100 * sum(1 for *_, d in october_pos if not d) / len(october_pos):.1f}%  (target 98%)")
print("Total value of October POs:", rupees(total_value))
print("Cap (5%):", rupees(cap))
print("Penalty before cap:", rupees(penalty))
print("Credit note to issue:", rupees(min(penalty, cap)))
