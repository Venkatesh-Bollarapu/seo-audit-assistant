# AI usage

## Tools and what I used them for

- **Claude (Anthropic)**: generated the first version of most of the code (crawler, metrics,
  API, tests) and the first drafts of the docs from my instructions about the brief.
- **Groq (Llama 3.3 70B)** / **Gemini**: inside the app, only to write the action list.

<!-- TODO (you): add anything else you actually used: ChatGPT, Copilot, Cursor, Google, MDN, Google Search Central docs ... -->

## Where the AI was wrong, and how it was caught

1. **Canonical tags were never detected.** The generated code passed a filter function to
   BeautifulSoup and treated its argument as a list of `rel` values. BeautifulSoup calls the
   filter once *per value* with a plain string, so the code looped over the letters of
   `"canonical"` and never matched. Every page was reported as "no canonical". Caught by the
   "valid site, everything passes" test failing with `2 without canonical`.

2. **Whole site treated as "off-site" when it runs on a port.** `is_internal` compared the
   hostname (no port) with the site host taken from `netloc` (with port). All fake-website tests
   passed because they use default ports. It only failed when I added a test with the real HTTP
   code against a local server on a random port: 0 pages crawled, "redirects off-site to
   itself". Lesson: the fake fetcher hid a bug in the real path.

3. **Wrong claim about Python's robots.txt parser.** The AI said `urllib.robotparser` uses the
   first matching rule instead of the longest one. I ran it on Python 3.13.18 and it returned the
   RFC answer. The claim is only true for older Python versions. I kept the custom parser (so
   results do not depend on the installed Python) but corrected the explanation in `robots.py`.

4. **A test that could never fail.** One generated assertion ended in `... or True`. It looked
   like a robots.txt check but always passed. Found by reading the test, not by running it.
   Rewriting it properly exposed a real gap: the link checker was still sending HEAD requests to
   URLs that robots.txt disallows. Fixed in `crawler.py` and the test now checks it.

5. **Random crawl order.** Links were stored in a `set`, so which 20 pages got crawled changed
   between runs. Switched to page order so the same site gives the same report.

<!-- TODO (you): add anything you find yourself while running it on your chosen site -->

## One part I wrote or checked without AI, and why

<!-- TODO (you): this has to be yours. Ideas:
- Open view-source: of 3 pages on your chosen site, count the title/meta lengths yourself,
  and compare them with the app's numbers.
- Click every link the app reports as broken and confirm it is really broken.
- Read the site's robots.txt yourself and check the bot table is right.
Write what you checked, what you found, and why you didn't want to trust the AI for it. -->

## With one more day

- Render JavaScript-heavy pages with Playwright when the server HTML is nearly empty.
- Check links concurrently (a thread pool) to cover bigger sites within the time limit.
- Save audits in SQLite so a marketer can compare this week with last week.
- Validate JSON-LD against schema.org required properties, not just "is it valid JSON".
