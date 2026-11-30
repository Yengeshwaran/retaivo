export interface CustomerBalance {
  customer: {
    id: string;
    name: string;
    locality: string;
  };
  balance_paise: number;
  breakdown?: {
    opening_paise: number;
    credit_sales_paise: number;
    payments_paise: number;
  };
  entries?: Array<{
    id: string;
    kind: string;
    amount_paise: number;
    ts: string;
    ref: string;
    source: string;
  }>;
}

export interface ReceivingSession {
  id: string;
  shop_id: string;
  supplier: {
    id: string;
    name: string;
  };
  po_id: string | null;
  mode: "three_way" | "invoice_vs_received";
  status: "open" | "proposed" | "closed" | "cancelled";
  source?: "voice" | "tap" | "import" | "extraction" | "system";
}

export interface ReconciliationResult {
  session_id: string;
  mode: "three_way" | "invoice_vs_received";
  reference?: Record<string, unknown>;
  rows: ReconciliationRow[];
  totals: Record<string, number>;
  disclaimer: string;
}

/** The shared contract leaves reconciliation row properties open. */
export type ReconciliationRow = Record<string, unknown>;

export interface SupplierRecord {
  id: string;
  name: string;
  aliases: string[];
}

export interface ProductCatalogueItem {
  id: string;
  canonical_name: string;
  brand: string;
  pack_size: string;
  unit: string;
  mrp_paise: number;
  aliases: string[];
}

export interface PendingAction {
  id?: string;
  kind?: string;
  status?: string;
  readback?: string;
}
