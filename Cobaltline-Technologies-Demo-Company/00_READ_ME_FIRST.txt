COBALTLINE TECHNOLOGIES - K-OS DEMO COMPANY PACK (IT SERVICES)
=============================================================

Cobaltline Technologies Pvt. Ltd. is a FICTIONAL IT services company (Pune and Bengaluru, about
180 people) created to demonstrate every feature of K-OS. Its clients - Aarogya Health Network,
Nilgiri Cooperative Bank and Bazaarline Retail - and the vendor CloudNova are also fictional.
Names, figures and contracts are invented. Web and email addresses end in .example.

The step-by-step guide (what to upload, what to click, what to ask, what answer to expect):
  "K-OS hands-on: Cobaltline Technologies demo company (IT services)"
  https://claude.ai/artifact/4stvVSVEGhDmNR4Tsmre7x

THE STORY IN ONE PARAGRAPH
On Saturday 14 November 2026 the patient portal Cobaltline runs for Aarogya Health Network was
down for 220 minutes: the database failed over to a standby whose TLS certificate had expired.
That costs a 20% service credit (Rs 2,40,000) under the MSA, the runbook has no certificate check,
and three more certificates expire in December. Meanwhile the fixed-price Nilgiri bank project has
used 82% of its cost budget, and a signed Rs 6,51,000 change request has not been billed yet.

QUICK START
1. Open https://k-os.onrender.com and create a workspace named "Cobaltline Technologies".
2. In the setup wizard choose "IT Services & Consulting".
3. Open Knowledge -> Upload and select files 01 to 19 (all at once is fine).
   File 20 and the code folder are used in the Write and Code apps, not uploaded.
4. Wait until every document shows "indexed", then follow the guide.

WHAT IS IN THE PACK
01  Employee Handbook (Word)                       Chat, Learn, Search - leave, on-call allowance
02  Information Security Policy ISP-01 (PDF)       Learn quiz, Chat - certificate rule 4.5
03  Runbook RB-DB-07 database failover (Word)      IT agent "Runbook Engineer" - missing step
04  Major Incident Procedure MIP-02 (PDF)          "How often must we update the client on a P1?"
05  MSA with Aarogya Health Network (PDF)          Contract analyzer, SLA credit bands
06  SOW with Nilgiri Cooperative Bank (Word)       IT agent "SOW Analyst" - scope and exclusions
07  Photo of a signed change request (JPG)         Scan a page / OCR - Rs 6,51,000 UPI change
08  CloudNova cloud invoice (PDF)                  Invoice analyzer - 744 hours billed in a 720-hour month
09  Resume - Kavya Reddy, Senior SRE (PDF)         Resume analyzer
10  Delivery & key accounts review (PowerPoint)    Chat, mind map
11  Delivery metrics FY27 (Excel, 4 sheets)        SQL Studio, Dashboards - availability, budget burn
12  Timesheets Oct-Nov 2026 (CSV)                  SQL: utilisation by team, bench
13  Service tickets Nov 2026 (CSV)                 SQL: SLA misses by client and priority
14  Invoices register FY27 (CSV)                   SQL: overdue receivables; is CR-NCB-007 billed?
15  Employees (CSV)                                Admin (invite the team), Graph
16  Projects and clients (CSV)                     SQL, Graph
17  TLS certificate inventory (CSV)                "Which certificates expire in December?" -> Tasks
18  Aarogya escalation emails (text)               Chat, Graph, Search
19  Incident review meeting transcript (text)      Meeting app -> minutes -> Tasks
20  Draft memo on the on-call rota (text)          Write app - paste it in
code/sla_credit_calculator.py                      Code app - Run shows the Rs 2,40,000 credit
code/utilisation_by_team.py                        Code app - utilisation against the 80% target
