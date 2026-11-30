import { useState } from "react";
import { StatusPill } from "../common/StatusPill";

interface DemoClaimProduct {
  id: string;
  name: string;
  unit: string;
}

const DEMO_SUPPLIERS = ["Saravana Traders", "Kaveri Agencies"] as const;

const DEMO_PRODUCTS: readonly DemoClaimProduct[] = [
  { id: "prd_12", name: "Surf Excel 1 kg", unit: "pack" },
  { id: "prd_07", name: "Fortune Sunlite Refined Oil 1 L", unit: "bottle" },
  { id: "prd_13", name: "Aashirvaad Atta 5 kg", unit: "bag" },
];

const DISCREPANCY_REASONS = [
  "Potential shortage",
  "Potential damage",
  "Potential rate variance",
] as const;

type DiscrepancyReason = (typeof DISCREPANCY_REASONS)[number];

interface ClaimPreview {
  supplier: string;
  invoiceRef: string;
  productName: string;
  productId: string;
  unit: string;
  expectedQty: number;
  receivedQty: number;
  shortfallQty: number;
  reason: DiscrepancyReason;
  summary: string;
}

export function ClaimsDemoView() {
  const [supplier, setSupplier] = useState<string>(DEMO_SUPPLIERS[0]);
  const [invoiceRef, setInvoiceRef] = useState("INV-DEMO-2026-1128");
  const [productId, setProductId] = useState(DEMO_PRODUCTS[0].id);
  const [expectedQty, setExpectedQty] = useState(10);
  const [receivedQty, setReceivedQty] = useState(8);
  const [reason, setReason] = useState<DiscrepancyReason>("Potential shortage");
  const [preview, setPreview] = useState<ClaimPreview | null>(() =>
    buildPreview(
      DEMO_SUPPLIERS[0],
      "INV-DEMO-2026-1128",
      DEMO_PRODUCTS[0],
      10,
      8,
      "Potential shortage",
    ),
  );

  const selectedProduct =
    DEMO_PRODUCTS.find((item) => item.id === productId) ?? DEMO_PRODUCTS[0];
  const liveShortfall = Math.max(0, expectedQty - receivedQty);

  function handleGenerate(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPreview(
      buildPreview(
        supplier,
        invoiceRef.trim() || "INV-DEMO-2026-1128",
        selectedProduct,
        expectedQty,
        receivedQty,
        reason,
      ),
    );
  }

  function handleReset() {
    setSupplier(DEMO_SUPPLIERS[0]);
    setInvoiceRef("INV-DEMO-2026-1128");
    setProductId(DEMO_PRODUCTS[0].id);
    setExpectedQty(10);
    setReceivedQty(8);
    setReason("Potential shortage");
    setPreview(
      buildPreview(
        DEMO_SUPPLIERS[0],
        "INV-DEMO-2026-1128",
        DEMO_PRODUCTS[0],
        10,
        8,
        "Potential shortage",
      ),
    );
  }

  return (
    <section className="directory-view">
      <div className="page-heading">
        <div>
          <p className="section-eyebrow">SUPPLIER DISCREPANCIES · DEMO WORKFLOW</p>
          <h1>Claims draft preview</h1>
          <p>Review a neutral supplier claim draft generated from sample delivery counts.</p>
        </div>
        <StatusPill tone="warning" dot>
          DEMO PREVIEW — NOT SUBMITTED
        </StatusPill>
      </div>

      <div className="demo-banner" role="note">
        <strong>Demo workflow only — no claim is persisted or sent to any supplier.</strong>
        <span>
          Claims APIs are not connected on this branch. Use this preview to inspect how RETAIVO
          formats a neutral claim draft using seeded supplier and product names.
        </span>
      </div>

      <div className="demo-split-grid">
        <form className="panel demo-form" onSubmit={handleGenerate}>
          <div className="panel-heading compact-heading">
            <div>
              <p className="section-eyebrow">DISCREPANCY INPUTS</p>
              <h2>Configure claim draft</h2>
            </div>
          </div>

          <div className="form-grid">
            <label className="form-field" htmlFor="claim-supplier">
              <span>Supplier</span>
              <select
                id="claim-supplier"
                value={supplier}
                onChange={(event) => setSupplier(event.target.value)}
              >
                {DEMO_SUPPLIERS.map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))}
              </select>
            </label>

            <label className="form-field" htmlFor="claim-invoice">
              <span>Invoice reference</span>
              <input
                id="claim-invoice"
                type="text"
                value={invoiceRef}
                onChange={(event) => setInvoiceRef(event.target.value)}
              />
            </label>

            <label className="form-field" htmlFor="claim-product">
              <span>Affected product</span>
              <select
                id="claim-product"
                value={productId}
                onChange={(event) => setProductId(event.target.value)}
              >
                {DEMO_PRODUCTS.map((product) => (
                  <option key={product.id} value={product.id}>
                    {product.name} ({product.unit})
                  </option>
                ))}
              </select>
            </label>

            <label className="form-field" htmlFor="claim-reason">
              <span>Discrepancy reason</span>
              <select
                id="claim-reason"
                value={reason}
                onChange={(event) => setReason(event.target.value as DiscrepancyReason)}
              >
                {DISCREPANCY_REASONS.map((option) => (
                  <option key={option} value={option}>
                    {option}
                  </option>
                ))}
              </select>
            </label>

            <label className="form-field" htmlFor="claim-expected">
              <span>Expected quantity ({selectedProduct.unit}s)</span>
              <input
                id="claim-expected"
                type="number"
                min={0}
                step={1}
                value={expectedQty}
                onChange={(event) =>
                  setExpectedQty(Math.max(0, Math.floor(Number(event.target.value) || 0)))
                }
              />
            </label>

            <label className="form-field" htmlFor="claim-received">
              <span>Received quantity ({selectedProduct.unit}s)</span>
              <input
                id="claim-received"
                type="number"
                min={0}
                step={1}
                value={receivedQty}
                onChange={(event) =>
                  setReceivedQty(Math.max(0, Math.floor(Number(event.target.value) || 0)))
                }
              />
            </label>
          </div>

          <p className="discrepancy-inline">
            Calculated discrepancy:{" "}
            <strong>
              {liveShortfall > 0
                ? `${liveShortfall} ${selectedProduct.unit}${liveShortfall === 1 ? "" : "s"} short`
                : "No unit shortfall"}
            </strong>
          </p>

          <div className="action-row">
            <button type="submit" className="primary-button">
              Generate claim preview
            </button>
            <button type="button" className="secondary-button" onClick={handleReset}>
              Reset example
            </button>
          </div>
        </form>

        <section className="panel claim-preview-card" aria-label="Generated claim draft preview">
          <div className="panel-heading compact-heading">
            <div>
              <p className="section-eyebrow">GENERATED CLAIM DRAFT</p>
              <h2>Claim preview</h2>
            </div>
            <StatusPill tone="warning">Draft preview only</StatusPill>
          </div>

          {preview && (
            <>
              <dl className="detail-list">
                <div>
                  <dt>Supplier</dt>
                  <dd>{preview.supplier}</dd>
                </div>
                <div>
                  <dt>Invoice reference</dt>
                  <dd>{preview.invoiceRef}</dd>
                </div>
                <div>
                  <dt>Affected product</dt>
                  <dd>
                    {preview.productName} <small className="record-id">({preview.productId})</small>
                  </dd>
                </div>
                <div>
                  <dt>Expected quantity</dt>
                  <dd>
                    {preview.expectedQty} {preview.unit}s
                  </dd>
                </div>
                <div>
                  <dt>Received quantity</dt>
                  <dd>
                    {preview.receivedQty} {preview.unit}s
                  </dd>
                </div>
                <div>
                  <dt>Discrepancy</dt>
                  <dd>
                    <strong>
                      {preview.shortfallQty > 0
                        ? `${preview.shortfallQty} units short`
                        : "0 units short"}
                    </strong>
                  </dd>
                </div>
                <div>
                  <dt>Discrepancy reason</dt>
                  <dd>{preview.reason}</dd>
                </div>
              </dl>

              <div className="claim-summary-box">
                <span className="alias-label">Claim summary</span>
                <p>{preview.summary}</p>
              </div>

              <p className="integration-note">
                Demo preview only. This draft has not been saved to the database or submitted to{" "}
                {preview.supplier}.
              </p>
            </>
          )}
        </section>
      </div>
    </section>
  );
}

function buildPreview(
  supplier: string,
  invoiceRef: string,
  product: DemoClaimProduct,
  expectedQty: number,
  receivedQty: number,
  reason: DiscrepancyReason,
): ClaimPreview {
  const shortfallQty = Math.max(0, expectedQty - receivedQty);
  const summary =
    shortfallQty > 0
      ? `Claim draft for ${supplier} referencing invoice ${invoiceRef}: ${product.name} shows a ${reason.toLowerCase()} of ${shortfallQty} ${product.unit}${shortfallQty === 1 ? "" : "s"} (${expectedQty} expected vs. ${receivedQty} received). Pending owner verification before sharing.`
      : `Claim draft for ${supplier} referencing invoice ${invoiceRef}: ${product.name} shows ${expectedQty} expected and ${receivedQty} received (${reason.toLowerCase()} flagged for owner review).`;
  return {
    supplier,
    invoiceRef,
    productName: product.name,
    productId: product.id,
    unit: product.unit,
    expectedQty,
    receivedQty,
    shortfallQty,
    reason,
    summary,
  };
}
