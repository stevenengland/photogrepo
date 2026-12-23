#!/usr/bin/env python3
"""PhotoPrism: a photo with user state goes missing in the master and comes back, index without and with cleanup.  sudo ./p4f_pp_cleanup.py"""
from p3_live import *
for lab, p, cl in (("index", X["m_gone_back"], False), ("index with cleanup", X["keep"], True)):
    print("## %s: %s\n  start     %s" % (lab, p, pp_state(p))); shutil.copy2(O + p, TMP + "/k"); os.unlink(O + p); refresh(L()); pp_index(cleanup=cl); print("  missing   %s; rows left in the database: files %s" % (pp_state(p), sql("select count(*) from files where file_name='%s'" % p)))
    if cl: refresh(L()); pp_index(cleanup=True)
    print("  write layer after that: %s" % ({k: v for k, v in L().run().items() if v and k != "masked"} or "nothing to carry over")); shutil.copy2(TMP + "/k", O + p); refresh(L()); pp_index(cleanup=cl); print("  back      %s" % pp_state(p))
