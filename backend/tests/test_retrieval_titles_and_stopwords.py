"""Search must find the document a question names.

Found on the live site with the IT-services demo pack: "Is any line on the
CloudNova invoice billed for more hours than November has?" retrieved the
MSA, the emails and the handbook - never the CloudNova invoice - so the model
answered "there is no information about the CloudNova invoice". The invoice's
line items do not repeat the vendor's name; the MSA says "invoice", "billed"
and "November" many times; stop words counted; and the hash embedder's vote
reordered BM25's correct first pick. Titles and headings now count, stop
words do not, and BM25's first places carry more weight.
"""
from fastapi.testclient import TestClient

from _feature_helpers import signup
from app.core.database import SessionLocal
from app.main import app
from app.rag.retrieval import hybrid_search

INVOICE = ("TAX INVOICE\nBilling period: 1-30 November 2026\n"
           "1 Compute app nodes 4,320 node-hours 1,23,120.00\n"
           "2 Managed PostgreSQL standby 744 hours 46,128.00\n"
           "Total payable 3,47,293\n")
MSA = "\n\n".join(
    f"Clause {i}. The Supplier invoices the monthly fee for November and every month. Any line billed "
    f"is payable within 45 days of the invoice; hours of planned maintenance are excluded, and the "
    f"invoice for that month is billed in advance." for i in range(1, 9))
SOW = ("Statement of Work SOW-NCB-01.\n\n3. Exclusions (out of scope)\n\n"
       "UPI payments integration. Mobile banking apps. Hardware and licences.")


def _workspace():
    with TestClient(app) as c:
        _, h, j = signup(c)
        for name, body in (("CloudNova_Invoice_Nov_2026.txt", INVOICE), ("MSA_Aarogya.txt", MSA),
                           ("SOW_Nilgiri.txt", SOW)):
            r = c.post("/api/documents/upload", headers=h, files={"file": (name, body.encode(), "text/plain")})
            assert r.status_code == 201, r.text
    return j["org"]["id"]


def test_the_named_document_comes_first():
    org = _workspace()
    with SessionLocal() as db:
        db.info["org_id"] = org
        hits = hybrid_search(db, "Is any line on the CloudNova invoice billed for more hours than November has?", k=3)
        assert "Cloudnova" in hits[0].title, [h.title for h in hits]
        hits = hybrid_search(db, "What is explicitly excluded from the SOW?", k=3)
        assert "Sow" in hits[0].title, [h.title for h in hits]
