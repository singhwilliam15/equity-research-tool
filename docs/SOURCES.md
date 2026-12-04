# Sources and what their terms say about automated access

Read on **5 December 2026** with a plain script (User-Agent `equity-research-tool/0.1`, one request every 3 seconds). Rule from
CLAUDE.md: automate a source only if its terms clearly allow it. If they forbid it, or are unclear, or could not be opened, William
downloads by hand into `data/inbox/` and the rest of the pipeline still runs. `automation_allowed` in `data/ir_pages.json` is
**false for every company** as a result.

| Source | robots.txt | Terms of use | Automated download? |
|---|---|---|---|
| Titan (titancompany.in) | allows annual-report paths (disallows /core, /search, /user and similar) | **Forbids it**: "not to use or attempt to use any engine, software, tool, agent or other device or mechanism (including ... spiders, robots ... or intelligent agents) to navigate or search this site". Page: titancompany.in/terms-%26-condtions | **No. By hand.** (Titan's site is not opened by scripts again.) |
| Tata Steel (tatasteel.com) | allows everything except /App_Data/ and /bin/ | Disclaimer page: you may download files "for personal use" and may not copy and distribute them elsewhere; silent on automation | **Unclear, so no. By hand.** |
| Sun Pharma (sunpharma.com) | allows the site except admin and a few upload paths | Terms page not found from the home page; the home page itself returned an error to a script | **Unclear, so no. By hand.** |
| Asian Paints (asianpaints.com) | allows most paths | Home page returned an error to a script; terms not read | **Unclear, so no. By hand.** |
| Britannia (britannia.co.in) | allows everything | Home page returned an error to a script; terms not read | **Unclear, so no. By hand.** |
| TCS (tcs.com), NTPC (ntpc.co.in) | 403 to a script | not readable | **No. By hand.** |
| Reliance (ril.com) | returned "Request Rejected" | not readable | **No. By hand.** |
| HDFC Bank (hdfc.bank.in), Eternal (eternal.com) | no response / 404 | not readable | **No. By hand.** |
| L&T (investors.larsentoubro.com) | 404 (no robots file) | not read | **Unclear, so no. By hand.** |
| BSE (bseindia.com) | robots.txt path returned the site's HTML page, not a rules file | no terms link found on the home page | **Unclear, so no. By hand.** BSE/NSE filing pages are the best source for XBRL results: William saves them. |
| NSE (nseindia.com, nsearchives.nseindia.com) | www redirects; the archives host has no robots file | terms not read | **Unclear, so no. By hand.** (Direct static PDF links given by William are fine to read once he saves the file.) |
| Screener.in, Trendlyne, Moneycontrol and other aggregators | not used | their terms restrict copying and public display | **Never used.** |

When a source's terms are later read and clearly allow automated access, update the row here with the date and the sentence relied on,
then set `automation_allowed` to true for that company in `data/ir_pages.json`.

Unverified, to confirm by William: the XBRL element names in `er/reports.py` (`XBRL_TAGS`) are the standard Ind AS element names as
recalled; the first real result file will show whether each one exists.
