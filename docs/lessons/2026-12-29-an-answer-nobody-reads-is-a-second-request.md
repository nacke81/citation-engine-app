# A reply nobody reads becomes a second request

What happened: a Directory's support team answered our fix form on 12/01 (ticket 347141). The relay file held the mail, but it held no text and no code path looked at it. The row stayed `submitted`, the next run sent the same form on 12/22, and the same answer came back 12/29. A seat then wrote "NM mail goes to the listings alias, which I cannot read", which was false: the relay file held both mails.

Rule: every channel a send can get an answer on needs a reader, and every send needs a check of that reader first. A "no mail found" is only a fact if the read itself succeeded, so the guard fails closed: an unreadable mailbox refuses a follow-up exactly as an unruled reply does. A first send is never read and never refused, so the guard cannot stall new work.

How to test it: golden fixtures from the real mails (names scrubbed) plus the marketing mails that must NOT match; a test that drives the send ENTRYPOINT (not a helper); a mutant copy with the guard call removed that turns the suite red. A matcher is tested on the look-alikes it will meet (a newsletter from `support@` that mentions "#11093", an `info@` sender with a ticket-looking subject): the first real-data run found one of those, not the fixtures.

Also learned: a repo copy of a script that names the business (its mail domain) trips the leak check, so the literal is assembled in code and the live copy is the same file. A behaviour that reads a mailbox on every run must send its notes to stderr, or the byte-identical replay test (stdout) turns red.
