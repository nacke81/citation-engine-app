# A status code is not a wall

What happened: round 1 of the Localstar reveal fix stretched the post-click wait and the live row still said `nap-incomplete`. A saved diagnostic read showed the click and the reveal both worked and the rendered text held the phone. The rendered document had been answered HTTP 403 (with the whole listing), and `get_page()` threw it away because `walled()` treats every 403 as a wall, keeping the plain page with the masked phone.

Rule: before changing a timing or a parser to explain a wrong verdict, save what the reader actually saw and replay it. Here the replay of the saved page said `match`, which pointed at the route choice, not the wait. Judge a wall by what the page says (wall text, no listing), not by its status alone, and keep the exception narrow: only 403, only with our own business block and no wall text.

How to test it: build the fixture from a saved real page (redacted), serve it as the status the live site used, and keep negatives (wall text, Cloudflare notice, 401, 429, 5xx, no business block). A model page written from a description cannot catch this.
