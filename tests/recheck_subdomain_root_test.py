"""A Directory-specific subdomain root is a permalink (t_d99f99ea). Run: python tests/recheck_subdomain_root_test.py (CI). Offline."""
import os, sys
os.environ["CE_DIRECTORIES_WRITE"] = "0"
HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["CE_IDENTITY"] = os.path.join(HERE, "test_identity.json")
sys.path.insert(0, os.path.join(HERE, "..", "job"))
os.environ["CE_PORTAL_ENV"] = os.path.join(HERE, "no-such-portal.env")
import recheck as R
ok = []
def check(n, c, d=""):
    ok.append(bool(c)); print(("PASS " if c else "FAIL ") + n + (f"  [{d}]" if d else ""), flush=True)

SUB = "https://nackemedia.hub.biz/"
check("S1 subdomain root of the Directory is not an entry page", not R._is_entry_page(SUB, "hub.biz"))
check("S2 _permalink returns it (listing_url)", R._permalink({"directory": "hub.biz", "listing_url": SUB}) == SUB)
check("S3 same for an evidence_url", R._permalink({"directory": "hub.biz", "evidence_url": SUB}) == SUB)
check("S4 SCC row id shape gets the same answer (no biz branch)", R._permalink({"id": "scc-create-hub", "directory": "hub.biz", "listing_url": SUB}) == SUB)
for bad, d in (("https://hub.biz/", "hub.biz"), ("https://www.hub.biz/", "hub.biz"), ("https://www.a.hub.biz/", "hub.biz"),
               ("https://evilhub.biz/", "hub.biz"), ("https://nackemedia.hub.biz.evil.com/", "hub.biz"),
               ("https://nackemedia.hub.biz/", "other.com"), ("https://nackemedia.hub.biz/", None),
               ("https://x.hub.biz/add", "hub.biz"), ("https://x.hub.biz/claim", "hub.biz"), ("https://x.hub.biz/claim?a=1", "hub.biz")):
    check("S5 still an entry page: %s (%s)" % (bad, d), R._is_entry_page(bad, d))
for bad, d in (("https://us.enrollbusiness.com/", "enrollbusiness.com"), ("https://m.yelp.com/", "yelp.com"), ("https://app.foursquare.com/", "foursquare.com"),
               ("https://nackemedia.example.com/", "example.com")):
    check("S8 not opted in, stays an entry page: %s (%s)" % (bad, d), R._is_entry_page(bad, d))
check("S9 _permalink on non-opted subdomain root is None", R._permalink({"directory": "enrollbusiness.com", "listing_url": "https://us.enrollbusiness.com/"}) is None)
check("S6 bare homepage row has no permalink", R._permalink({"directory": "hub.biz", "listing_url": "https://hub.biz/"}) is None)
check("S7 legacy one-arg call unchanged", R._is_entry_page("https://showmelocal.com/") and not R._is_entry_page("https://a.example/listing/x-1"))
print("%d/%d passed" % (sum(ok), len(ok))); sys.exit(0 if all(ok) else 1)
