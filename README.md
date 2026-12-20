# Invoice Bridge

An authenticated e-invoicing release workspace for source-system mappings, scenario testing, validation and artifact generation. The service is designed for a **single-node deployment with persistent storage**. Review the deployment and compliance boundaries before using real invoices.

![Invoice Bridge architecture](docs/architecture.svg)

## Release console

- **Mapping design** — import XLSX/CSV requirements, edit field rules, and map source JSON fields to XML paths. The example includes one-level repeated line items and attributes.
- **Scenario engine** — save immutable revisions, execute positive and negative XML scenarios, and require a separate approver before building.
- **Build pipeline** — transform source JSON or accept XML, validate it, and store XML, validation evidence and a PDF specification. A reconciled, supported UBL invoice also produces an invoice PDF.
- **Peppol reference catalog** — browse curated UBL business-term paths and linked national rules for DE, SE and NO. These are reference paths. Your ERP/PUF paths must come from your source-system mapping.
- **Optional Peppol validation** — execute pinned, operator-provisioned UBL XSD and EN 16931 / Peppol XSLT artifacts through Saxon. Custom validation alone does not establish Peppol compliance.
- **Prediction lab** — train a per-currency median/MAD amount baseline, report holdout MAE and score observations for human review.
- **Operations** — role-based access, signed browser sessions, CSRF origin checks, audit events, idempotent builds and a durable email outbox with retry.

## Run locally

Python 3.11+ and Node.js for JavaScript checks are required. Java is needed only for the optional Peppol validator.

```bash
python -m venv .venv
# Activate the environment for your shell.
python -m pip install -e '.[production,test]'
python scripts/dev.py
```

Open **http://127.0.0.1:8000**. The development launcher prints temporary operator, reviewer and admin keys to the terminal. Sign in with the operator key. This launcher binds to loopback and uses HTTP solely for local development.

### Try a complete release

1. Select **Load example**. Review the rules, source mapping and two scenarios.
2. Save a new revision and run its scenarios.
3. Sign out and sign in with the reviewer key. Select the revision and approve it.
4. Sign back in as the operator. Choose **Source JSON**, generate a new idempotency key and run the build.
5. Download the generated XML, invoice PDF, specification PDF and validation report from build history.

The bundled UBL example is a **custom-profile demonstration**, not a certified Peppol invoice. The example source is in `examples/source-data.json` and the mapping in `examples/source-mapping.json`.

## Requirements and mappings

XLSX imports read the first worksheet. CSV and XLSX require **PUF Path** and **Field name** headers. Optional columns are **Data type**, **Required**, **Min**, **Max**, **Allowed values** and **Notes**. Use `|` to separate allowed values. Review inferred rules before approval.

Source mappings are ordered JSON entries. Each entry has a target `path` and either a dotted `source` path or a scalar `value`. For repeated groups, use `[]` in the source path and the same `repeat` target for every field in the group.

```json
[
  {"path":"/ubl:Invoice/cbc:ID","source":"invoice_id"},
  {"path":"/ubl:Invoice/cac:InvoiceLine/cbc:InvoicedQuantity",
   "source":"lines[].quantity","repeat":"/ubl:Invoice/cac:InvoiceLine"}
]
```

Paths support `ubl`, `cbc`, `cac`, unprefixed names and terminal `@attribute` segments. Mapping order determines XML element order. Review the full example for required UBL ordering and currency attributes. One level of repetition is supported.

## Production configuration

Copy `.env.example` to `.env` and replace every placeholder with independent, random secrets. Never commit the file. Set `INVOICE_ORIGIN` to the exact HTTPS origin exposed by your ingress. Configure at least one operator and a separate approver. Tokens must contain at least 32 characters. Admins can audit and approve, and cannot approve their own revisions.

| Setting | Purpose |
|---|---|
| `INVOICE_ORIGIN` | Public HTTPS origin for browser CSRF checks |
| `INVOICE_SESSION_SECRET` | HMAC session signing secret |
| `INVOICE_API_KEYS` | JSON map of named principals to role and token |
| `INVOICE_DB` | SQLite database on persistent local storage |
| `SMTP_HOST`, `SMTP_PORT` | SMTP STARTTLS endpoint, normally port 587 |
| `SMTP_USER`, `SMTP_PASSWORD` | OCI Email Delivery SMTP credentials |
| `ALERT_FROM`, `ALERT_TO` | Approved sender and operations recipient |

```bash
docker compose build
docker compose up -d api
# After configuring SMTP credentials:
docker compose --profile alerts up -d
```

Compose binds the API to loopback. Terminate TLS at a trusted reverse proxy or managed load balancer and forward to the service. The container runs as a non-root user. Configure resource limits, encrypted storage, network restrictions, secret management, backup and restore, monitoring, and an identity integration appropriate to your organization.

### OCI deployment

The Docker image is OCI-compatible. Use the **Publish OCI image** GitHub Actions workflow manually to push a commit-tagged image to GHCR, or build and push it to OCI Container Registry using your authorized registry credentials. See [OCI registry concepts](https://docs.oracle.com/en-us/iaas/Content/Registry/Concepts/registryconcepts.htm).

For this SQLite deployment, run the API and optional alert worker on one OCI Compute host with an encrypted local block volume mounted at `/data`. Place an HTTPS load balancer in front of the host. Restrict inbound access to the load balancer and outbound access to approved SMTP endpoints. OCI Container Instances can run the image, but ephemeral storage and shared network filesystems are unsuitable for this SQLite WAL design. Use a managed transactional database and a shared artifact store before scaling to multiple hosts.

Configure an approved sender and SMTP credentials in [OCI Email Delivery](https://docs.oracle.com/en-us/iaas/Content/Email/Concepts/setting-up-email-submission.htm). Failure alerts contain event and reference IDs only. Delivery is at least once, with exponential retry. Monitor pending outbox entries and worker health.

## Official Peppol validation

The catalog links to the [UBL syntax tree](https://docs.peppol.eu/poacc/billing/3.0/syntax/ubl-invoice/tree/), [national rule methodology](https://docs.peppol.eu/poacc/billing/3.0/national-rules/) and individual country rules. Rules depend on the release and applicable countries. The catalog is a curated starting point and does not automatically track every country.

Obtain the matching official validation artifacts from [OpenPeppol releases](https://github.com/OpenPEPPOL/peppol-bis-invoice-3/releases) and the [EN 16931 validation releases](https://github.com/ConnectingEurope/eInvoicing-EN16931/releases). Prepare the UBL schema and dependencies plus matching compiled XSLT stylesheets for EN 16931 and Peppol, and a compatible Saxon-HE JAR. Verify the release and provenance independently.

Place the files in a read-only bundle. Its `manifest.json` has this shape.

```json
{
  "release": "approved-release-id",
  "saxon_jar": "saxon/saxon-he.jar",
  "ubl_xsd": "ubl/maindoc/UBL-Invoice-2.1.xsd",
  "stylesheets": ["rules/en16931.xsl", "rules/peppol.xsl"],
  "sha256": {
    "saxon/saxon-he.jar": "<sha256>",
    "ubl/maindoc/UBL-Invoice-2.1.xsd": "<sha256>",
    "rules/en16931.xsl": "<sha256>",
    "rules/peppol.xsl": "<sha256>"
  }
}
```

Include every imported schema dependency in `sha256`. Set `PEPPOL_BUNDLE_DIR` and `PEPPOL_MANIFEST_SHA256` to the bundle directory and independently verified manifest hash. Mount the bundle read-only and provide Java in the runtime. The service verifies pinned files before use. Select **Peppol BIS 3** in the release editor. The validator executes XSD and both stylesheets and records SVRL findings. Fatal findings block builds. No official artifacts are bundled or downloaded automatically.

## API

Use `Authorization: Bearer <principal-token>` for service clients. Browser sessions use secure, HTTP-only, same-site cookies. Cookie-authenticated writes require the configured Origin.

| Endpoint | Purpose |
|---|---|
| `GET /api/catalog?country=DE` | Reference terms and national links |
| `POST /api/studio/requirements` | Parse XLSX base64 or CSV content |
| `POST /api/specs` | Create immutable revision with rules, cases and mapping |
| `POST /api/specs/{id}/test` | Run scenario suite |
| `POST /api/specs/{id}/approve` | Independent approval |
| `POST /api/specs/{id}/transform` | Preview source JSON to XML |
| `POST /api/builds` | Build with spec_id, idempotency_key and source or xml |
| `GET /api/builds/{id}/files/{name}` | Download artifact |
| `POST /api/models` | Train amount baseline from observations |
| `POST /api/models/{id}/score` | Score amount and currency |
| `GET /api/audit`, `GET /api/alerts` | Admin audit and outbox status |
| `GET /health/live`, `GET /health/ready` | Health probes |

Builds are stored locally. External Peppol transmission requires an accredited access-point integration and is outside this service. The PDF renderer supports Latin-1 and a limited reconciled UBL subset. Complex discounts, charges, prepayments and rounding are rejected for invoice PDF rendering. Non-UBL source XML receives a specification PDF.

## Verification

```bash
python -m unittest discover -s tests -v
node --check web/app.js
node --check web/studio.js
node --check web/production.js
```

CI runs the tests and builds the container. The tests exercise authorization, scenario gates, independent approval, source transformation, idempotency, PDF output, model scoring and alert queue processing. Test the official Peppol bundle against its release fixtures and your jurisdiction's requirements before go-live.

## Operational boundaries

The database, audit records and artifacts contain sensitive data. Apply retention, encryption and access controls. Rotate tokens and the session secret through your secret manager. Audit records are application-level records and need an external tamper-resistant sink for regulated deployments. SQLite is intended for one host. The application needs a security review, load testing, disaster-recovery testing and organizational approval before a production rollout. No cloud resources or external invoice deliveries are provisioned by this repository.
