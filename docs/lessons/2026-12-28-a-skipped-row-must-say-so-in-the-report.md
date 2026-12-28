# A row the job did not read must say so in its own report line

What happened: `recheck --any-state --write` skipped a created-unlisted row on purpose and recorded why, but the report printed only `created-unlisted -> created-unlisted` and the summary said `1 rows read`. The operator spent two card runs and a second site read before Nate found the guard in the code.

Rule: when code decides not to act, the decision goes into the same output the operator reads: the verdict column, the reason, and a summary that counts it apart. A field set in a result dict that no printer reads is the same as no field.

How to test it: a golden test on the printed text (verdict word, reason, summary counts) plus a zero-fetch assertion, and a parity test that the same row is read under the command the message points to.

Also learned: an NM live Proof must carry the NM business's own phone and the queue's canonical must match the approved identity, so a test fixture takes both from `businesses.identity_of("NM")`, not from a made-up business.
