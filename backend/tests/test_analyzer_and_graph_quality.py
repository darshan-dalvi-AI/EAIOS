"""Found while loading a realistic Indian manufacturing company into K-OS.

- The fallback document analyzer (used when no AI model answers) said "no
  amounts found" on a GST invoice whose amounts are written 8,03,344.00 under
  an "Amount (₹)" header, missed dates like "12 November 2026", and found "no
  skills" in a quality engineer's resume because it only knew software terms.
- The knowledge graph of a company with a few spreadsheets was dominated by
  SELECT, FROM, LIMIT, Yes and Paid — words from K-OS's own table summaries
  and from status columns, not names from the company's documents.
"""
from app.services.analyze import RX_DATE, RX_MONEY, RX_RISK, RX_SKILL
from app.services.kgraph import extract_entities


def test_indian_amounts_and_dates_are_recognised():
    text = ("Invoice date 12 November 2026, due 2026-12-27. Taxable value 6,80,800.00; "
            "IGST 1,22,544.00; invoice total 8,03,344.00. Credit note Rs 77,150. Price ₹1,850.")
    money = RX_MONEY.findall(text)
    assert "8,03,344.00" in money and "Rs 77,150" in money and "₹1,850" in money
    assert {"12 November 2026", "2026-12-27"} <= set(RX_DATE.findall(text))


def test_skills_outside_software_are_recognised():
    text = "8D problem solving, PPAP, APQP, PFMEA, SPC, MSA, CMM, Minitab, Power BI, IATF 16949, Six Sigma."
    found = {m.group(0).lower() for m in RX_SKILL.finditer(text)}
    assert {"8d", "ppap", "spc", "cmm", "minitab", "iatf 16949", "six sigma"} <= found


def test_table_boilerplate_and_status_words_are_not_entities():
    chunk = ("[STRUCTURED TABLE dt_ab12_1 — 'orders' from 'Sales Orders'] 94 rows × 11 columns, materialized in the "
             "SQL database. The SQL Agent can query it directly, e.g. SELECT * FROM dt_ab12_1 LIMIT 10\n"
             "columns: po_number (TEXT), customer (TEXT), on_time (TEXT)\nsample rows:\n"
             "PO-ORN-1042 | Orion Motors Ltd. | No | Paid\nPO-ORN-1047 | Orion Motors Ltd. | Yes | Open\n"
             "Deccan Steel Traders supplies billets. Yes Paid Open.")
    names = {name for name, _ in extract_entities(chunk, max_entities=30)}
    assert "Orion Motors Ltd" in names and "Deccan Steel Traders" in names
    assert not names & {"SELECT", "FROM", "LIMIT", "TABLE", "TEXT", "SQL", "The SQL Agent", "Yes", "Paid", "Open"}
    assert not any(set(n.split()) <= {"Yes", "Paid", "Open", "No"} for n in names)


def test_it_skills_and_services_contract_risks_are_recognised():
    """An SRE resume found only 'aws, azure, docker, kubernetes, python, sql';
    a fixed-price SOW with liquidated damages showed 'no risk language'."""
    resume = "Kubernetes, Helm, Terraform, Ansible; CI/CD with Jenkins. PostgreSQL (Patroni), Prometheus, Grafana, Linux, ITIL v4."
    found = {m.group(0).lower() for m in RX_SKILL.finditer(resume)}
    assert {"terraform", "ansible", "ci/cd", "jenkins", "postgresql", "prometheus", "grafana", "linux", "itil"} <= found
    sow = "Cobaltline will pay liquidated damages of 0.5% per week. Service credits apply. Exclusions: UPI."
    risks = {m.group(0).lower() for m in RX_RISK.finditer(sow)}
    assert {"liquidated damages", "service credits", "exclusions"} <= risks
