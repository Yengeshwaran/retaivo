import { type ChangeEvent, useState } from "react";
import { formatPaiseToRupees } from "../../lib/format";
import { EmptyState } from "../common/EmptyState";
import { StatusPill } from "../common/StatusPill";

interface ReceivingSummaryProps {
  detailed?: boolean;
  onOpenReceiving?: () => void;
  onOpenClaims?: () => void;
}

interface DemoInvoiceLine {
  id: string;
  productId: string;
  productName: string;
  unit: string;
  invoiceQty: number;
  receivedQty: number;
  unitRatePaise: number;
  status: "Matched" | "Potential shortage" | "Potential damage";
  note: string;
}

interface DemoInvoice {
  supplierName: string;
  supplierId: string;
  poRef: string;
  invoiceNumber: string;
  invoiceDate: string;
  sourceLabel: string;
  lines: DemoInvoiceLine[];
}

const SAMPLE_DEMO_INVOICE: DemoInvoice = {
  supplierName: "Saravana Traders",
  supplierId: "sup_01",
  poRef: "po_01",
  invoiceNumber: "INV-DEMO-2026-1128",
  invoiceDate: "2026-11-28",
  sourceLabel: "Prepared sample invoice (matches seeded po_01)",
  lines: [
    {
      id: "line_1",
      productId: "prd_07",
      productName: "Fortune Sunlite Refined Oil 1 L",
      unit: "bottle",
      invoiceQty: 12,
      receivedQty: 10,
      unitRatePaise: 10000,
      status: "Potential shortage",
      note: "2 bottles short vs. invoice count",
    },
    {
      id: "line_2",
      productId: "prd_12",
      productName: "Surf Excel 1 kg",
      unit: "pack",
      invoiceQty: 10,
      receivedQty: 8,
      unitRatePaise: 10000,
      status: "Potential damage",
      note: "2 packs marked damaged during inspection",
    },
    {
      id: "line_3",
      productId: "prd_13",
      productName: "Aashirvaad Atta 5 kg",
      unit: "bag",
      invoiceQty: 5,
      receivedQty: 5,
      unitRatePaise: 28000,
      status: "Matched",
      note: "Count matches invoice",
    },
  ],
};

export function ReceivingSummary({
  detailed = false,
  onOpenReceiving,
  onOpenClaims,
}: ReceivingSummaryProps) {
  const [invoice, setInvoice] = useState<DemoInvoice | null>(null);
  const [uploadedFileMeta, setUploadedFileMeta] = useState<{
    name: string;
    sizeBytes: number;
  } | null>(null);
  const [confirmedAt, setConfirmedAt] = useState<string | null>(null);

  if (!detailed) {
    return (
      <section className="receiving-summary panel">
        <div className="panel-heading">
          <div>
            <p className="section-eyebrow">GOODS RECEIVING</p>
            <h2>Receiving summary</h2>
          </div>
          <span className="integration-tag">Demo preview available</span>
        </div>
        <EmptyState
          title="No receiving API connected"
          description="Live receiving transactions are not connected on this branch. Open the Receiving tab to inspect an interactive demo invoice preview."
        />
        {onOpenReceiving && (
          <div className="compact-actions">
            <button type="button" className="secondary-button" onClick={onOpenReceiving}>
              Open demo receiving preview
            </button>
          </div>
        )}
      </section>
    );
  }

  function handleLoadSample() {
    setUploadedFileMeta(null);
    setConfirmedAt(null);
    setInvoice(SAMPLE_DEMO_INVOICE);
  }

  function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    setUploadedFileMeta({ name: file.name, sizeBytes: file.size });
    setConfirmedAt(null);
    setInvoice({
      ...SAMPLE_DEMO_INVOICE,
      sourceLabel: `Attached file "${file.name}" (preview populated with deterministic sample lines; OCR is not connected)`,
    });
  }

  function handleConfirmPreview() {
    setConfirmedAt(
      new Intl.DateTimeFormat("en-IN", {
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      }).format(new Date()),
    );
  }

  function handleReset() {
    setInvoice(null);
    setUploadedFileMeta(null);
    setConfirmedAt(null);
  }

  const totalPaise = invoice
    ? invoice.lines.reduce((sum, line) => sum + line.invoiceQty * line.unitRatePaise, 0)
    : 0;
  const potentialDiscrepancyLines = invoice
    ? invoice.lines.filter((line) => line.status !== "Matched").length
    : 0;

  return (
    <section className="directory-view">
      <div className="page-heading">
        <div>
          <p className="section-eyebrow">GOODS RECEIVING · DEMO WORKFLOW</p>
          <h1>Receiving invoice preview</h1>
          <p>Inspect a sample delivery invoice and discrepancy summary before backend receiving APIs are connected.</p>
        </div>
        <StatusPill tone="warning" dot>
          DEMO WORKFLOW — NOT PERSISTED
        </StatusPill>
      </div>

      <div className="demo-banner" role="note">
        <strong>Interactive demo workflow only — does not persist a real goods-receiving transaction.</strong>
        <span>
          Backend receiving and OCR extraction APIs are not connected on this branch. Loading a
          sample invoice or attaching a file runs locally in the browser and never writes to the
          SQLite database.
        </span>
      </div>

      <section className="panel directory-panel">
        <div className="panel-heading compact-heading">
          <div>
            <p className="section-eyebrow">STEP 1 · INVOICE SOURCE</p>
            <h2>Load sample invoice or attach a file</h2>
          </div>
        </div>

        <div className="action-row">
          <button type="button" className="primary-button" onClick={handleLoadSample}>
            Load prepared sample invoice
          </button>
          <label className="secondary-button file-upload-button" htmlFor="demo-invoice-upload">
            Attach invoice file (local preview)
            <input
              id="demo-invoice-upload"
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.webp,.xlsx,.csv"
              onChange={handleFileChange}
            />
          </label>
          {invoice && (
            <button type="button" className="ghost-button" onClick={handleReset}>
              Clear preview
            </button>
          )}
        </div>

        {uploadedFileMeta && (
          <p className="data-disclaimer">
            Local file attached: <strong>{uploadedFileMeta.name}</strong> (
            {Math.max(1, Math.round(uploadedFileMeta.sizeBytes / 1024))} KB). No OCR or server
            upload occurred; deterministic sample line items are displayed below for review.
          </p>
        )}

        {!invoice ? (
          <EmptyState
            title="No demo invoice loaded yet"
            description="Choose 'Load prepared sample invoice' or attach a local file to inspect the receiving review screen."
          />
        ) : (
          <div className="invoice-review">
            <div className="invoice-meta-grid">
              <div className="meta-tile">
                <small>Supplier</small>
                <strong>{invoice.supplierName}</strong>
                <span>{invoice.supplierId}</span>
              </div>
              <div className="meta-tile">
                <small>Invoice number</small>
                <strong>{invoice.invoiceNumber}</strong>
                <span>PO ref: {invoice.poRef}</span>
              </div>
              <div className="meta-tile">
                <small>Invoice date</small>
                <strong>{invoice.invoiceDate}</strong>
                <span>{potentialDiscrepancyLines} potential discrepancies</span>
              </div>
              <div className="meta-tile">
                <small>Invoice total</small>
                <strong>{formatPaiseToRupees(totalPaise)}</strong>
                <span>Integer-paise demo calculation</span>
              </div>
            </div>

            <p className="muted-copy">{invoice.sourceLabel}</p>

            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Product</th>
                    <th className="num-col">Invoiced</th>
                    <th className="num-col">Received</th>
                    <th className="num-col">Unit rate</th>
                    <th className="num-col">Line total</th>
                    <th>Review flag</th>
                  </tr>
                </thead>
                <tbody>
                  {invoice.lines.map((line) => (
                    <tr key={line.id}>
                      <td>
                        <strong>{line.productName}</strong>
                        <small className="record-id">
                          {line.productId} · {line.note}
                        </small>
                      </td>
                      <td className="num-col">
                        {line.invoiceQty} {line.unit}s
                      </td>
                      <td className="num-col">
                        {line.receivedQty} {line.unit}s
                      </td>
                      <td className="num-col">{formatPaiseToRupees(line.unitRatePaise)}</td>
                      <td className="num-col">
                        <strong>{formatPaiseToRupees(line.invoiceQty * line.unitRatePaise)}</strong>
                      </td>
                      <td>
                        <StatusPill tone={line.status === "Matched" ? "success" : "warning"}>
                          {line.status}
                        </StatusPill>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="action-row review-footer">
              <button
                type="button"
                className="primary-button"
                onClick={handleConfirmPreview}
                disabled={Boolean(confirmedAt)}
              >
                {confirmedAt ? "Demo preview confirmed" : "Confirm demo preview"}
              </button>
              {onOpenClaims && (
                <button type="button" className="secondary-button" onClick={onOpenClaims}>
                  Open Claims draft preview
                </button>
              )}
            </div>

            {confirmedAt && (
              <div className="confirm-notice" role="status">
                <strong>Demo preview confirmed locally at {confirmedAt}.</strong> No goods-receiving
                transaction was persisted to the database.
              </div>
            )}
          </div>
        )}
      </section>
    </section>
  );
}
