<p align="center"><img src="static/img/emblem-512.png" width="150" alt="SECTACTICS emblem: a shield holding a report, a database and a rising bar chart"></p>

# SECTACTICS

Load almost any table of records and get an interactive dashboard of the questions a manager would ask of it, plus two
written reports: a standard corporate report and a plain-language public summary. The same engine also runs a full
security-incident risk assessment (risk index, 5 x 5 register, clusters, controls, regulatory exposure) when the file
turns out to be an incident log.

> The bundled data is **fictional**: a business-orders file and a security-incident file (three made-up organisations,
> eleven sites). Reports generated from them are watermarked "sample data". Nothing here is a real analysis of a real organisation.

## Run it

```bash
pip install -r requirements.txt
python app.py                      # http://127.0.0.1:5000
```

Click **Try sample sales data** (or **Try sample security incidents**), or drop in your own file.

Tests: `python -m pytest tests -q` (263 tests, about 2 minutes; the 8 browser tests are skipped if Playwright or Chromium is not installed, and the 3 parser tests if Node is missing).

## What it reads

Only data, database and code-that-holds-data files are accepted. The file's **contents** decide how it is read; the extension is only a
tie-breaker (a CSV saved as `.xlsx`, a JSON file named `.csv` and a file with no extension all work).

| Kind | Accepted |
|---|---|
| Excel | `.xlsx` `.xlsm` `.xls`, and OpenDocument `.ods`; every sheet is offered in a table picker |
| Flat files | CSV, TSV, semicolon- and pipe-separated text, in any text encoding (UTF-8, UTF-16, legacy code pages). A one-column file needs a `.csv` or `.tsv` name |
| JSON | JSON (flat, nested, wrapped), JSON Lines, GeoJSON, and NoSQL exports: MongoDB extended JSON and `.bson` dumps, DynamoDB scans, Firestore documents, Elasticsearch / OpenSearch results and `_bulk` files, CouchDB views |
| MySQL and other SQL | scripts from MySQL / MariaDB (`mysqldump`), PostgreSQL (`pg_dump`, including `COPY ... FROM stdin`), SQL Server, SQLite and Cassandra (`.cql`): the `CREATE TABLE` and `INSERT` statements are read as text, every other statement is skipped |
| Databases | SQLite files (`.db` `.sqlite` `.sqlite3`), opened read-only; every table is offered |
| Python | a `.py` file holding the data as literals: `pd.DataFrame({...})`, a list of dicts, a dict of lists, rows with `columns=[...]`, `pd.read_csv(StringIO("""..."""))`, a dict of several frames |
| R | a `.R` file holding the data as literals: `data.frame(...)`, `tibble(...)`, `tribble(...)`, `dput()` output, `read.csv(text = "...")`, a list of frames. `.rds` / `.RData` files are read when `pyreadr` is installed |
| Columnar | Parquet and Feather when `pyarrow` is installed |
| Wrappers | `.gz`, `.bz2`, `.xz` and `.zip`, only when the files inside are accepted ones (for example `dump.sql.gz` from `mysqldump`) |

**Python, R and SQL files are never run.** Python is parsed with `ast` and R with a small parser of its own; only literal values are
understood (numbers, strings, `None`/`NA`, lists, dicts, `c()`, `1:5`, `rep()`, `seq()`, dates written as text). A table that is built by
a loop, by random numbers or by reading another file is reported as "not read" instead of being run. SQL statements other than
`CREATE TABLE` and `INSERT` / `COPY` (`ATTACH`, `PRAGMA`, `DROP`, `load_extension` ...) are ignored, so a hostile script has nothing to execute.

**Refused with a plain message:** Word, PowerPoint, PDF, pictures and scans, RTF, web pages (HTML), XML, YAML/TOML/INI, Markdown, log files, plain-text
documents, Jupyter notebooks, Stata / SAS / SPSS / dBase / Access files, pickles and NumPy files (pickles can run code), ORC, HDF5 and `.xlsb`.
An earlier version accepted these; they were removed on purpose, so nothing needs OCR, LibreOffice or a document parser.

Before analysing, the file is tidied: the header row is found (title lines above it are skipped), totals rows and footnotes are
removed, blank rows and columns dropped, and each column is typed (date, time, number, yes/no, identifier, category, name,
free text). Anything it did is listed under **About this data**.

A file of more than 1,000,000 lines is refused (filter or sample it first), as are empty files and files with no readable table.
Parquet and Feather need `pyarrow`, and R `.rds` / `.RData` need `pyreadr`; without them the message says so and what to upload instead
(for R: `dput(your_data)` saved as a `.R` file works with no extra package).

## Two ways of reading a file

1. **General data (the default).** Sales, orders, finance, HR, operations, surveys, tickets, logs. No particular column is required.
2. **Security incidents.** Used only when the file looks like an incident log (an incident date plus several security
   headers such as category, severity, site). The banner at the top says which way the file was read and why, and has a button to
   switch. Severity is optional here: if missing it is derived or defaulted, with a plain warning.

## General analysis

Everything is computed from the data; no language model writes the findings. Each finding states its evidence and confidence. A
pattern is reported only if it passes a statistical test **corrected for the number of comparisons made**, so pure noise
produces no findings (`tests/test_briefing.py` checks that, and that planted patterns are found).

| Question a manager asks | How it is answered |
|---|---|
| How much is there? | Size, period, the main measure (totalled if it adds up, averaged if not) |
| Is it changing? | Automatic period (8 to 40 periods, partial periods left out); exact binomial test of recent against prior windows; Spearman trend; standout periods by median/MAD; day-of-week chi-square |
| Where is it concentrated? | Share by each category, with the top three combined |
| What looks unusual? | Tukey fences (on a log scale for skewed money values) |
| What explains the differences? | Kruskal-Wallis by group with Bonferroni correction and an effect size; yes/no rates by group (chi-square, Cramer's V); numbers that move together (Spearman) |
| Can I rely on it? | Quality score 0 to 100: completeness, duplicates, junk values, future dates, spelling variants, mostly-empty rows |
| What should we do next? | Recommended actions ordered by priority, with owners and timeframes in the report |

## Ask your data

There is no chat box. After testing the question-and-answer bot in a browser, it was removed: on the public report it refused
almost every question, and on the standard report it could answer only what a fixed list of phrasings anticipated. It is replaced by:

* **Ready-made questions**, grouped by topic, each with a plain-language answer, a chart, a table, and the method used. Search them
  by keyword or filter by topic.
* **Live filters** (date range and up to four categories). Every answer and chart recomputes for the filtered records.
* **Build your own question**: choose what to measure (count, total, average, median, largest, share of "Yes") and how to group it
  (any category, month/week/day, day of week, or size bands), and the chart, answer and table update. Only choices the
  data supports are offered; anything else is refused by the server.

## Interactive features

* **Click a chart to filter.** Click a bar, or a point on a trend line, and the whole page narrows to those records. Each choice
  becomes a removable chip in a bar that stays at the top while you scroll, with the record count ("743 of 2,460 records"). Bars
  that stand for no single value ("Other (n)", "(not recorded)", size bands) are not clickable. Day of week works too. In
  incident mode the filter applies to the questions and Build your own only; the summary at the top stays whole-file, and the bar says so.
* **Preview before analysing.** After an upload, a review screen lists every column with the type it was detected as, how much of it
  is empty and some example values, above the file's first rows. For each column you can leave it out, rename it, or set its type
  (date, number, Yes/No, category, label, ID, free text). A choice that cannot work (for example reading words as dates) is refused in
  plain words and nothing changes. Names of columns you leave out are not repeated in the notes or in either report. "Skip this
  step after future uploads" is remembered in the browser; **Review columns** reopens the screen later. Incident mode supports leaving out and renaming only.
* **My board.** Every question card, the builder and any answer from the palette has a pin button. Pinned charts collect in a
  **My board** section: move earlier or later (buttons, or drag the grip), remove, or print only the board. Up to 30 pins are
  kept in this browser only (`localStorage`); they are not sent to the server and do not follow you to another browser.
* **Command palette (Ctrl+K or ⌘K).** One box to jump to a section or question, apply a filter value, run an action, or **ask a
  question in plain words**, for example `average revenue by region for Online`, `top 3 products by revenue`, `late share by
  product in 2024`, `revenue trend last 6 months`, `total units on Monday`. It understands measures, groupings, top N, category
  values, months, years, quarters, "last N months" and weekdays, using only columns and values present in the data. It never guesses:
  a word it cannot match, or a negation ("not", "except"), gets an explanation instead of a different answer. The answer is
  drawn from the same endpoint as Build your own question, and can be pinned, opened in the builder, or applied as a page filter.
* **Keyboard.** Ctrl/⌘ K and Esc always work; `?` lists the shortcuts. Single-key shortcuts (`/` search, `j` / `k` next or previous
  section, `f` filters, `c` clear filters, `b` board, `t` top) never fire while typing and can be switched off in that list.
  The palette is a labelled dialog with a focus trap, and returns focus to where you were.

## Accounts and saved analyses

Sign in and every file you upload is kept for 30 days, together with how you read it, so you can come back and reopen the analysis.
After 30 days it is deleted automatically.

* **Who.** Only signed-in people. Nothing is kept for anyone else, and the bundled samples are never kept. Saving needs the
  `cryptography` package; if it is missing the feature switches itself off (the rail shows no account button) rather than store anything unencrypted.
* **What is kept.** The uploaded file, encrypted (Fernet: AES-128 with an HMAC) under `SECTACTICS_DATA_KEY` or, if that is not set, a key
  file `workspace/.data_key`; one file per analysis, mode 0600. Beside it, a small record: the name, how it was read (mode, table, the
  column choices made in the preview, kept up to date if you change them later), size and dates. Reopening reads the file again, so
  every question, filter, chart and both reports behave exactly as on the day of the upload. Filters and open sections are not kept; pins stay in the browser.
* **For how long.** 30 days from the upload (`SECTACTICS_SAVE_DAYS`); opening it does not extend that. An expired analysis is refused
  on access and deleted by a sweep at start-up and every hour (the file first, then its record; strays left by a crash are cleared too).
  You can delete one analysis at any time (two clicks), or delete the account (asks for the password), which removes everything at once.
* **Limits.** 10 analyses and 200 MB per person (`SECTACTICS_MAX_SAVED`, `SECTACTICS_MAX_SAVED_MB`). Beyond a limit the file is still
  analysed; the person is told it was not saved and why.
* **Accounts.** Email and password (10 to 128 characters, not a common one). Passwords are stored as a scrypt hash. Five wrong attempts
  lock the account for 10 minutes; an unknown email and a wrong password give the same message and take the same time; sign-up,
  sign-in and reset are also rate-limited per address. There is no mail server, so a forgotten password is recovered with a **recovery
  code** shown once at sign-up (100 bits, stored only as a keyed hash, single use, replaced by a new one when used). Changing or
  resetting the password signs out every other browser. Signing out clears the analysis from the server session, so the next person
  at a shared computer sees nothing.
* **Isolation.** Every lookup names the signed-in person as well as the analysis, and ids are random 144-bit tokens, so another person's id
  just gives "not found". `tests/test_accounts.py` covers this (and was checked by removing the check on purpose: the test fails).

For production set your own key and keep a copy of it. A lost key makes saved files unreadable (they would expire in 30 days anyway):

```bash
export SECTACTICS_DATA_KEY=$(python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
```

## Security-incident mode: the schema

`sectactics/schema.py` defines 104 columns: the 54 you supplied plus 50 added for other branches of security (physical,
cyber, insider, fraud, fire and safety, executive protection, supply chain, business continuity, compliance, insurance,
corrective-action tracking and risk scoring). `data/` holds the sample dataset in eight forms:

| File | Kind |
|---|---|
| `sectactics_incidents.xlsx`, `.csv` | spreadsheet / flat |
| `sectactics_incidents.db`, `.sql` | SQL (SQLite file and dump) |
| `sectactics_incidents.json`, `.jsonl` | NoSQL documents |
| `sectactics_incidents_mongo_export.json` | MongoDB extended JSON |
| `sectactics_incidents_nested_documents.json` | nested documents (500 sample records) |

Regenerate with `python scripts/make_sample_data.py` (deterministic). It also writes `sample_business_orders.csv`, the general-data sample (2,460 orders; planted on purpose: the West region grows, one product dominates value, a few very large orders, a March spike, some missing regions and one duplicated block).

### How the risk is scored

* **Risk register (ISO 31000 style, 5 x 5).** Impact = the worst of severity, financial, records-affected, downtime and injury
  bands. Likelihood comes from the annualised frequency of a category at a site. Inherent = L x I. Residual = inherent reduced
  by up to 50% according to how well controls performed. Residual 17 or more is Critical, 10 or more High, 5 or more Medium.
* **SECTACTICS Risk Index (0-100)** per site and organisation: severity load 30%, financial loss 15%, overdue backlog 15%,
  repeat incidents 10%, response against targets 10%, regulatory exposure 10%, rising load 10%. Bands: 55 Critical, 40 High, 25 Medium.
* **Direct loss** = `Financial_Impact` + `Penalty_Amount`. Response cost and insurance claims are reported separately.
* **Clusters** are weekly bursts far above a site's normal level (Poisson test, corrected for the number of windows checked).
* **Direction** is an exact binomial test of the latest six months against the six before.
* **Triage model** (can intake details predict severe incidents?) is trained on earlier incidents, scored once on the latest
  25%, graded Useful / Modest / Weak by hold-out AUC (0.70 / 0.60), and only if the 95% bootstrap interval clears 0.5, because a small hold-out can score 0.6 on pure noise (about 1 in 40 noise datasets still reaches Modest). On the sample it is **Weak** for all three
  organisations (only the pooled data reaches Modest), and the reports say so. Never use it to judge individuals.

All thresholds live in `config.py`. They are defaults, not industry constants: calibrate them to your own estate. For example,
the regulatory-exposure saturation point was loosened (0.10 to 0.30) after it pinned nine of eleven sample sites at 100.

## Reports

| | Standard report | Public summary |
|---|---|---|
| Audience | the people who run the business | everyone |
| General data | headline and key figures, scope and method, what each column was taken to mean, findings ranked by priority with evidence, analysis by question with charts and tables, data quality, recommendations with owners and timeframes, limitations, glossary | the period covered, whether activity is rising, steady or falling, a size band and a completeness band |
| Incident data | scope, method, index, 5x5 matrix, register, clusters, root causes, controls, response, regulatory and financial exposure, findings with evidence, treatment plan, outlook, limitations, glossary | overall level in words, direction, a reporting-activity band, what everyone can do |
| Formats | PDF, DOCX, plus a Python and an R data pack | PDF, DOCX, plus a Python and an R data pack |
| Cost | paid (Razorpay) | free |

**Data packs.** Each report also comes as `..._data.py` and `..._data.R`: the report's own tables (key figures, results by question, the
risk register and so on) as literals, so they load with no files to find: `from SECTACTICS_Standard_Report_data import TABLES`
gives a dict of pandas DataFrames, and `source("SECTACTICS_Standard_Report_data.R")` gives a list called `tables` of data frames.
Numbers written as plain numbers in the report become numbers; everything else stays text exactly as the report shows it. A pack is built
from the same document as the PDF, so it holds nothing the report does not: the public summary's pack carries only the direction, the
size band, the completeness band and the advice, and the standard report's packs are handed out only after payment, like its PDF and DOCX.
The app reads its own packs back, so a pack can be uploaded again.

Which files are offered is `REPORT_FORMATS` in `config.py` (`"pdf", "docx", "py", "r"`). The exporters can still write HTML; add `"html"`
to that tuple to offer it again.

The public summary is built from a minimal `public_view()`. Column names, category values, names, amounts, counts and findings never reach it.
`tests/test_public_leak.py` (incident data) and `tests/test_briefing_app.py` (general data) search every public rendering for
every confidential value and column name and for any stray number. What the public report *does* show is controlled by
`PUBLIC_POLICY` in `config.py`. Set any item to `False` to withhold it.

## Payments (Razorpay)

```bash
export RAZORPAY_KEY_ID=rzp_test_xxx RAZORPAY_KEY_SECRET=xxx RAZORPAY_WEBHOOK_SECRET=xxx
export SECTACTICS_PRICE_INR=4999 SECTACTICS_ENV=production SECTACTICS_SECRET_KEY=<random 32+ bytes>
```

1. Create **test-mode** keys in the Razorpay dashboard and start with those.
2. Add a webhook to `https://<your-host>/api/pay/webhook` for `payment.captured` and `order.paid` with your webhook secret.
3. Pay with Razorpay's test cards, then confirm the Standard report unlocks.

Flow: the server creates the order for the configured price, Checkout opens in the browser, the checkout signature
(HMAC-SHA256 of `order_id|payment_id`) is verified server-side, and the signed webhook confirms the same payment so a closed
tab cannot lose it. The webhook amount and currency must match the order. A purchase is tied to one report; it unlocks that
organisation's report only. Download links are signed, expire in 24 hours, work up to 10 times and are bound to the buyer's
browser session.

With no keys set and `SECTACTICS_ENV` not `production`, a clearly labelled **demo checkout** completes the flow with no money
moving. It is switched off in production and whenever live keys are present.

> **Not verified:** the Razorpay integration was tested against mocked responses and known HMAC vectors, not the live service
> (the build environment has no outbound access to it). Run through test mode before taking real payments.

## Branding

The emblem (a shield around a report, a database and a rising bar chart) was supplied by the project owner. It is used in four places: the
top of the side rail, the browser tab icon and touch icon, a very faint fixed layer behind the whole page (6 to 6.5% opacity,
no clicks, hidden when printing and in high-contrast mode), and the top of this README. The files are in `static/img/`; the
background and rail copies were cut out of the original image so only the emblem remains. To change how faint the page layer is, edit `--emblem-opacity` at the end of
`static/app.css`; to remove it, delete the `body::before` rule. The PDF and DOCX reports do not carry the emblem.
The original image also carried the word "SENTINEL" under the emblem; that wordmark is **not** used, because the product is called SECTACTICS.

## Security notes

CSRF token on every POST; upload size limit, unknown binary files refused, unpack-size, member-count and line-count limits; uploaded files are parsed in memory and deleted (the one exception is a signed-in person's upload, kept encrypted for 30 days; see Accounts and saved analyses); uploaded SQL, Python and R files are parsed as text and never executed (pickles, notebooks and archives of code are refused); SQLite files are opened read-only behind an authoriser and a time limit; filters and chart-builder choices are validated against the data's own columns;
spreadsheet formula-injection protection on exports; all data written with `textContent` (no HTML injection); CSP and other
security headers; per-IP rate limits; scrypt password hashes, lockout after repeated wrong passwords, per-person checks on every saved analysis; per-session workspaces purged when idle. Put the app behind HTTPS and a production
WSGI server (for example `gunicorn -w 1 --threads 8 app:app`; state is in-process, so use one worker or add shared storage).

## Layout

```
app.py                 web app (uploads, dashboard, question and builder endpoints, accounts and saved analyses, reports, payment)
config.py              every threshold, weight, price and policy toggle
sectactics/            readers (what is accepted), sqltext (SQL scripts), codedata (Python and R files), nosql (document-database exports, BSON),
                       datapack (reports as .py and .R), tabular (tidy and typing), ingest (mode choice), briefing (general analysis),
                       briefing_reports, accounts (sign-in, 30-day saved analyses), schema, generator, loader, engine, insights, charts, docmodel, reports, payments, exporters
static/, templates/    front end: app.js (shell, incident dashboard), ask.js (questions, filters, builder), preview.js (column review),
                       board.js (My board), palette.js (Ctrl+K and shortcuts), query.js (typed question parser), account.js (sign-in, saved analyses); hand-built SVG charts
data/                  incident sample in 8 forms, plus sample_business_orders.csv
scripts/               make_sample_data.py (regenerates both samples, deterministic)
tests/                 263 tests (test_branding.py: logo files and background rules; test_interactive.py: click-to-filter tags, column choices, typed-question parser; test_accounts.py: sign-in, saving, expiry, isolation; test_browser.py: real Chromium)
```

## Known limits

* One organisation per report in incident mode; the dashboard also shows all organisations together.
* Free text and log data get a limited analysis (word counts, rhythm), not a deep one. Findings describe patterns in the file; they do not prove cause.
* Small files are described rather than tested: below 30 records the analysis says so, and below 20 dated records change over time is not analysed.
* The sample data is synthetic: its clusters were planted, so finding them demonstrates the detector, not real-world accuracy.
* Run-rate outlook is a run-rate, not a forecast.
* Hold-out sizes are small for single organisations; read the model grade, not just the AUC.
* Python and R files are read, not run: data built by a loop, random numbers, another file or the network is reported as not read. Only the common ways of writing a table are understood (see What it reads).
* SQL scripts are read by their `CREATE TABLE` and `INSERT` / `COPY` statements. Views, `INSERT ... SELECT`, stored procedures and database-computed values (`NOW()`, `CAST(0x... AS ...)`) are not data in the file and come back empty. The MySQL, PostgreSQL, SQL Server, SQLite and CQL readers were tested on generated dumps in each dialect, not on every export tool in the wild.
* R `.rds` / `.RData` and Parquet / Feather were not exercised in the build environment (their packages are not installed there); they give a plain message when the package is missing.
* State is per process (see Security notes).
* The typed question understands one measure, one grouping and filters; it does not do arithmetic between measures, "not" or "except", or comparisons between two periods. It says so rather than answering something else.
* **Accounts: no email is verified or sent.** The email is only a sign-in name. If both the password and the recovery code are lost the account cannot be recovered (its saved analyses would expire in 30 days regardless).
* **Accounts: the encryption protects a copied disk or backup of `workspace/saved`, not someone who controls the running server**, because the key is on that server unless you keep it in an environment variable or secret store. It is not a substitute for disk encryption and access control. Deleting after 30 days applies to the live files; copies in your own backups are yours to expire.
* **Accounts: payment is not tied to the account.** A standard report bought in one browser has to be bought again after reopening the analysis in another (download links are bound to the browser session).
* Sign-in lasts until the browser is closed; there is no "remember me". Saved analyses live in one SQLite database and one folder under `workspace/`, so this is a single-server design.
* If you run this for other people's data you are holding their emails and uploads; write a privacy notice and check what the law where you operate requires (for example India's Digital Personal Data Protection Act, 2023). That is outside what this project does.
* Pins and shortcut settings live in the browser (`localStorage`), so they are lost if site data is cleared and are not shared between browsers. Drag-to-reorder was tested with a mouse; on a touch screen use the Earlier / Later buttons.
* The interactive pages were checked in Chromium only (light, dark and phone width), not in Firefox or Safari.
