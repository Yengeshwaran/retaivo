import { useCallback, useEffect, useState } from "react";
import type { SupplierRecord } from "../../types/business";
import { EmptyState } from "../common/EmptyState";
import { StatusPill } from "../common/StatusPill";

export function SuppliersView() {
  const [suppliers, setSuppliers] = useState<SupplierRecord[]>([]);
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadSuppliers = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await fetch("/api/v1/suppliers", {
        headers: { "X-Shop-Id": "shop_demo" },
      });
      if (!res.ok) throw new Error(`Suppliers request failed (${res.status}).`);
      const data = (await res.json()) as { suppliers?: SupplierRecord[] };
      setSuppliers(Array.isArray(data.suppliers) ? data.suppliers : []);
    } catch (err: unknown) {
      setSuppliers([]);
      setError(err instanceof Error ? err.message : "Could not load suppliers.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadSuppliers();
  }, [loadSuppliers]);

  const normalizedQuery = query.trim().toLowerCase();
  const filtered = normalizedQuery
    ? suppliers.filter((supplier) => {
        const haystack = [supplier.name, supplier.id, ...supplier.aliases].join(" ").toLowerCase();
        return haystack.includes(normalizedQuery);
      })
    : suppliers;

  return (
    <section className="directory-view">
      <div className="page-heading">
        <div>
          <p className="section-eyebrow">SHOP DIRECTORY · LIVE DATABASE</p>
          <h1>Suppliers</h1>
          <p>Seeded supplier records and voice aliases stored for Sri Murugan Stores.</p>
        </div>
        <StatusPill tone="success" dot>
          {`Live database (${suppliers.length})`}
        </StatusPill>
      </div>

      <section className="panel directory-panel">
        <div className="directory-toolbar">
          <label className="search-field" htmlFor="supplier-search">
            <span className="sr-only">Search suppliers</span>
            <input
              id="supplier-search"
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search suppliers by name or alias (e.g. Saravana, Kaveri, சரவணா)..."
            />
          </label>
          <span className="directory-count">
            Showing {filtered.length} of {suppliers.length} suppliers
          </span>
        </div>

        <p className="data-disclaimer">
          Showing stored supplier IDs, names, and spoken aliases only. Supplier phone numbers,
          addresses, and GST details are not stored in the current shop record.
        </p>

        {loading ? (
          <div className="state-box" role="status">
            Loading suppliers from the shop database...
          </div>
        ) : error ? (
          <div className="state-box state-box-error" role="alert">
            <p>{error}</p>
            <button type="button" className="secondary-button" onClick={() => void loadSuppliers()}>
              Retry
            </button>
          </div>
        ) : filtered.length === 0 ? (
          <EmptyState
            title={query.trim() ? "No matching suppliers" : "No suppliers recorded"}
            description={
              query.trim()
                ? `No supplier matched "${query.trim()}". Try clearing the search filter.`
                : "Seeded suppliers will appear here when loaded in the shop database."
            }
          />
        ) : (
          <div className="supplier-grid">
            {filtered.map((supplier) => (
              <article key={supplier.id} className="supplier-card">
                <div className="supplier-card-header">
                  <div>
                    <small className="record-id">{supplier.id}</small>
                    <h2>{supplier.name}</h2>
                  </div>
                  <StatusPill tone="neutral">Shop record</StatusPill>
                </div>
                <div className="alias-section">
                  <span className="alias-label">Spoken &amp; written aliases</span>
                  {supplier.aliases.length > 0 ? (
                    <div className="alias-list">
                      {supplier.aliases.map((alias) => (
                        <span key={alias} className="alias-chip">
                          {alias}
                        </span>
                      ))}
                    </div>
                  ) : (
                    <p className="muted-copy">No aliases recorded.</p>
                  )}
                </div>
              </article>
            ))}
          </div>
        )}
      </section>
    </section>
  );
}
