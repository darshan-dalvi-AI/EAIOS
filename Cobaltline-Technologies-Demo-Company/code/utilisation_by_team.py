"""Billable utilisation by team, 5 Oct - 29 Nov 2026 (8 weeks).

Hours are the team totals from 12_Timesheets_Oct-Nov_2026.csv.
Cobaltline's target is 80% billable. Bench staff count in the team they belong to.
Open this file in K-OS's Code app and press Run.
(Cobaltline Technologies is a fictional company created to demonstrate K-OS.)
"""
TARGET = 80.0

# team: (billable hours, total logged hours)
teams = {
    "Cloud & SRE":      (872, 1266),
    "App Development":  (2060, 2532),
    "Data Engineering": (290, 620),
    "QA":               (574, 640),
    "Security":         (280, 326),
}

print(f"{'Team':<18}{'Billable':>10}{'Logged':>9}{'Util %':>9}  vs target")
for team, (billable, logged) in sorted(teams.items(), key=lambda kv: kv[1][0] / kv[1][1]):
    pct = billable / logged * 100
    flag = "below" if pct < TARGET else "ok"
    print(f"{team:<18}{billable:>10,}{logged:>9,}{pct:>8.1f}%  {flag}")

b = sum(v[0] for v in teams.values())
t = sum(v[1] for v in teams.values())
print(f"{'All delivery':<18}{b:>10,}{t:>9,}{b / t * 100:>8.1f}%")
