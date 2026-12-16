"""OEE (overall equipment effectiveness) for one line and month.

OEE = availability x performance x quality. Change the numbers below to any
row of 12_Production_FY27.xlsx and press Run in K-OS's Code app.
(Kestrel Forge is a fictional company created to demonstrate K-OS.)
"""
available_hours = 520        # Line 1, October 2026
downtime_hours = 96          # thermocouple failures and a die change on P-02
ideal_rate_per_hour = 18     # parts per running hour at rated press speed
produced = 7160
rejected = 221

run_hours = available_hours - downtime_hours
availability = run_hours / available_hours
performance = min(1.0, produced / (run_hours * ideal_rate_per_hour))
quality = (produced - rejected) / produced
oee = availability * performance * quality

for name, value in [("Availability", availability), ("Performance", performance), ("Quality", quality), ("OEE", oee)]:
    print(f"{name:<13}{value:6.1%}")
print("World-class OEE is about 85%; Kestrel's target is 80%.")
