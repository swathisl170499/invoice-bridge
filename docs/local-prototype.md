# Invoice Bridge

A local-first e-invoicing workspace for mapping source-system records into a canonical invoice model. It includes a browser UI, Python HTTP backend, SQLite persistence, batch ETL, validation, and PDF / JSON / basic UBL XML exports.

## Mapping studio

Use **Mapping studio** to prepare a source-system validation specification.

1. Upload an XLSX workbook or CSV with **PUF Path** and **Field name** headers. The first worksheet is read. Optional headers are **Data type**, **Required**, **Min**, **Max**, **Allowed values** and **Notes**.
2. Expand each field to review the proposed type, required flag, numeric bounds, allowed values and business notes. Allowed values use the `|` separator. Local proposals are inferred from field names when the workbook omits constraints.
3. Upload a UTF-8 sample XML and run checks. The validator checks well-formedness, required values, supported types, numeric bounds and allowed values. Paths use absolute element names such as `/Invoice/ID` or `/p:Invoice/p:ID/@scheme`. Prefixes must be declared in the sample XML. Unprefixed names match by local name.
4. Optionally upload a standalone XSD for schema validation. Install the optional dependency first with `python -m pip install -e ".[validation]"`. XSD imports and includes are disabled. Without an XSD, the report explicitly marks schema validation as not run.
5. Download the PDF specification for business and source-system review. It includes the reviewed rules, current XML check evidence when a sample is loaded, and approval lines. PDF generation re-runs the checks. The app does not send the PDF to an external system.

Try **Load example** for a sample workflow. Example files are in `examples/requirements.csv` and `examples/source-invoice.xml`.

When an AI provider is configured, **Propose rules with AI** sends field names and PUF paths to that provider. It does not send XML values. AI proposals can change types and required flags, so review them before handoff. Use an approved provider for sensitive field names.

The checks operate on all values matched by each path. They do not enforce per-parent cardinality, cross-field business rules or jurisdiction-specific compliance. Notes are guidance for the source owner, not executable rules. Workbook formulas are not executed. Review inferred rules and any regulatory requirements with the source owner.

## Start

Requires Python 3.11 or newer. No runtime packages are required.

```bash
python run.py
```

Open http://127.0.0.1:8000. The first start seeds two clearly marked example invoices. Use `--no-seed` for an empty workspace, `--port 8080` to change the port, or `--db /path/to/workspace.sqlite` to select storage.

## Workflow

1. Select **Import & map** and upload CSV or JSON, or try the bundled example.
2. Review suggested field matches. Optionally upload a mapping document in JSON or CSV.
3. Preview validation and calculated totals, then save the batch. Invalid records are retained for review and cannot be exported as PDF or XML.
4. Open an invoice in the register to download JSON, PDF or UBL XML.

CSV uses one row per line item. Rows with the same invoice number are grouped and must have consistent header values. JSON accepts a record, an array of records, or an object with a `records` array. Nested line arrays are supported. See `examples/` for working source and mapping files.

### Mapping documents

JSON mappings contain `mapping` for invoice fields and `line_mapping` for line fields. Values are source paths, including dotted paths for nested objects. For CSV mapping documents use `target,source` headers, with line targets prefixed by `lines.` such as `lines.quantity,qty`. Supported invoice fields are invoice_number, issue_date, due_date, currency, seller.name, seller.tax_id, buyer.name, buyer.tax_id and lines. Line fields are description, quantity, unit_price and tax_rate. Dates use ISO YYYY-MM-DD and tax rates are percentages.

### Database ETL

Read a source SQLite table in read-only mode and persist the result:

```bash
python -m invoice_bridge.etl --source source.sqlite --table invoice_rows \
  --mapping examples/mapping.json --db data/invoices.sqlite
```

The table must exist and contain at most 10,000 rows. The importer uses the same transformation and validation logic as uploads. Other databases can export CSV or JSON, or integrate through the HTTP endpoints.

### Optional AI mapping

Local suggestions use deterministic field-name matching and require no model. To enable model-assisted suggestions, set these environment variables before starting:

```bash
export INVOICE_AI_URL=https://your-provider.example/v1
export INVOICE_AI_MODEL=your-model
# Optional, when required by your provider
export INVOICE_AI_KEY=your-api-key
python run.py
```

The URL must support OpenAI-compatible `/chat/completions`. Selecting **Suggest with AI** sends source field names and target field names to the configured provider. It does not send invoice values. Field names may themselves be sensitive, so configure an approved endpoint. Suggestions are constrained to known source names and must be reviewed. The application never automatically submits invoices to tax authorities.

## Architecture

- `web/` — responsive, dependency-free browser workspace.
- `invoice_bridge/server.py` — local HTTP routes, input limits and static assets.
- `invoice_bridge/mapping.py` — shared ingestion, mapping, validation and decimal calculations.
- `invoice_bridge/store.py` — parameterized SQLite persistence.
- `invoice_bridge/etl.py` — read-only source database batch importer.
- `invoice_bridge/studio.py` — workbook ingestion, proposed rules, XML checks and specification PDFs.
- `web/studio.js` — mapping studio review and handoff UI.
- `invoice_bridge/ai.py` — opt-in model-assisted mapping adapter.
- `invoice_bridge/exports.py` — portable PDF and basic UBL XML exporters.
- `tests/` — transformation, storage and export tests.

## Verification

```bash
python -m unittest discover -s tests -v
node --check web/app.js
node --check web/studio.js
```

CI runs the tests on Python 3.11–3.13.

## Deployment and compliance

This is a local development application. It binds to loopback by default and has no user authentication, tenant isolation or production deployment controls. Do not expose it directly to the internet. For production, add authentication and authorization, TLS, encrypted storage, retention controls, audit logging, backups and appropriate operational monitoring.

PDF output uses built-in Helvetica with Latin-1 character support. Add embedded fonts for other scripts. UBL output is a basic Invoice document and is not certified for any jurisdiction, Peppol, EN 16931 or Indian GST e-invoicing. Production submission requires the applicable schema, business-rule validation, tax identifiers, signing and government or network integration. Tax calculations use per-line two-decimal half-up rounding; confirm the required rules for your jurisdiction. Repeated imports create new runs and may duplicate invoices.
