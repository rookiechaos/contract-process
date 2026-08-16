# Japanese Contract Review and Deadline Workflow

A local-first workflow for Japanese SMB contracts. It accepts text-based PDF and
DOCX contracts, extracts the parties and term, identifies automatic renewal and
termination-notice windows, calculates the next actionable deadline, records a
reviewable risk checklist, and exports approved contract data and reminder CSV.

This tool is an administrative review aid, not legal advice. Every machine result
starts as `needs_review`. A contract with structural validation errors cannot be
approved or exported as an approved record.

## Outputs

- Contract title and type
- Parties and their contractual roles
- Effective, start, original end, and current renewed-term end dates
- Automatic-renewal status and renewal period
- Termination/renewal-refusal notice period
- Separate structured deadline items when renewal refusal and mid-term termination
  use different notice windows
- Calculated termination notice deadline and status
- Next actionable notice deadline when the current renewal window was already missed
- Governing law and first-instance jurisdiction when identifiable
- Structured risk items with code, severity, and a short non-quoted explanation
- Validation codes, source SHA-256, review status, and reminder schedule

The risk rules currently flag incomplete parties or terms, automatic renewal,
unclear notice windows, one-sided rights, potentially unlimited liability, broad IP
transfer, non-compete terms, unrestricted subcontracting, unclear confidentiality
duration, and missing governing-law, jurisdiction, or anti-social-forces clauses.

## Install and run locally

```bash
cd contract
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env

contract-workflow init-db
contract-workflow process ./incoming --recursive
contract-workflow inspect
```

The `process` JSON output includes the requested summary fields and risk items.
Approve only after a person compares the structured result with the source:

```bash
contract-workflow review DOCUMENT_ID --status approved --reviewer-id legal-ops-001
contract-workflow export-json --output output/contracts.json
contract-workflow export-reminders --output output/reminders.csv
contract-workflow export-review-queue --output output/確認一覧.csv
contract-workflow export-dashboard --output output/契約確認ボード.html
contract-workflow summary
```

The review queue uses Japanese headers and UTF-8 BOM for Excel. The dashboard is a
single local HTML file with no external scripts, fonts, analytics, or network calls.
It omits contract body text, but it still contains party names and contract metadata;
store and share it under the same internal access policy as the contract register.
For routine work, employees may pass an exact filename instead of the management ID:

```bash
contract-workflow review 業務委託契約書.pdf --status approved --reviewer-id soumu-001
```

If two files have the same name, the command fails closed and asks for the management ID.

If extraction needs correction, apply a small reviewed JSON patch first. Amendments
are allowlisted, audited, and always return the record to `needs_review`:

```bash
contract-workflow amend DOCUMENT_ID --patch correction.json --editor-id legal-ops-001
```

Exports include approved records by default. `--include-needs-review` is diagnostic
only and must not feed an operational reminder system.

## Deadline semantics

- Month-based notice windows use calendar-month subtraction, not `30 * months`.
- End-of-month dates are clamped safely, such as March 31 minus one month becoming
  February 28 or 29.
- When a fixed contract has already renewed and the renewal cycle is known, the
  workflow advances to the current term before calculating the next notice deadline.
- Indefinite contracts do not receive an invented end-date deadline.
- Business-day clauses are conservatively stored as day counts and require human
  confirmation because Japanese holidays and contract-specific calendars differ.
- Multiple notice obligations remain separate in `deadline_items`. The calculated
  primary reminder follows the automatic-renewal clause; employees must also review
  any separate mid-term cancellation deadline shown in the structured record.

## Security and privacy

- Only PDF and DOCX are accepted, with extension and signature checks.
- Encrypted PDFs, malformed XML, oversized files, excessive pages, ZIP bombs, and
  entity-expansion DOCX files are rejected.
- Full page text is not stored by default. SHA-256 text digests remain for audit.
- CSV formula-like cells are neutralized.
- The repository contains no customer contracts, credentials, or production data.
- Keep `data/` and `output/` on encrypted, access-controlled storage.

## Known boundaries

- Image-only/scanned PDFs are detected but require OCR or manual review; this version
  does not silently guess from an unreadable scan.
- Legacy binary `.doc`, password-protected files, handwritten amendments, tables
  represented only as images, and tracked-change semantics are not auto-approved.
- The local parser is strongest for common Japanese `甲`/`乙`, contract-period,
  automatic-renewal, and notice clauses. Unusual drafting always needs legal review.
- It does not determine enforceability, fairness, regulatory compliance, holiday
  calendars, electronic-signature validity, or whether a clause is legally advisable.

## Verification

```bash
ruff check src tests
pytest -q
```
