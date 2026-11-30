import { useCallback, useEffect, useState } from "react";
import { formatPaiseToRupees } from "../../lib/format";
import type { ProductCatalogueItem } from "../../types/business";
import { EmptyState } from "../common/EmptyState";
import { StatusPill } from "../common/StatusPill";

export function InventoryView() {
  const [products, setProducts] = useState<ProductCatalogueItem[]>([]);
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadProducts = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await fetch("/api/v1/products", {
        headers: { "X-Shop-Id": "shop_demo" },
      });
      if (!res.ok) throw new Error(`Product catalogue request failed (${res.status}).`);
      const data = (await res.json()) as { products?: ProductCatalogueItem[] };
      setProducts(Array.isArray(data.products) ? data.products : []);
    } catch (err: unknown) {
      setProducts([]);
      setError(err instanceof Error ? err.message : "Could not load the product catalogue.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadProducts();
  }, [loadProducts]);

  const normalizedQuery = query.trim().toLowerCase();
  const filtered = normalizedQuery
    ? products.filter((product) => {
        const haystack = [
          product.canonical_name,
          product.brand,
          product.pack_size,
          product.unit,
          product.id,
          ...product.aliases,
        ]
          .join(" ")
          .toLowerCase();
        return haystack.includes(normalizedQuery);
      })
    : products;

  return (
    <section className="directory-view">
      <div className="page-heading">
        <div>
          <p className="section-eyebrow">PRODUCT CATALOGUE · LIVE DATABASE</p>
          <h1>Inventory &amp; product catalogue</h1>
          <p>Seeded product master records with MRP and multilingual voice aliases.</p>
        </div>
        <StatusPill tone="success" dot>
          {`Catalogue (${products.length} items)`}
        </StatusPill>
      </div>

      <section className="panel directory-panel">
        <div className="info-banner" role="note">
          <strong>Product catalogue only — stock quantities are not tracked yet.</strong>
          <span>
            This view displays real seeded catalogue fields (product name, brand, pack size, unit,
            integer-paise MRP, and voice aliases). Stock-on-hand counts and low-stock alerts are
            intentionally omitted until inventory ledger endpoints are connected.
          </span>
        </div>

        <div className="directory-toolbar">
          <label className="search-field" htmlFor="inventory-search">
            <span className="sr-only">Search product catalogue</span>
            <input
              id="inventory-search"
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search products by name, brand, or alias (e.g. Fortune, Atta, ஃபார்ச்சூன், आटा)..."
            />
          </label>
          <span className="directory-count">
            Showing {filtered.length} of {products.length} products
          </span>
        </div>

        {loading ? (
          <div className="state-box" role="status">
            Loading product catalogue from the shop database...
          </div>
        ) : error ? (
          <div className="state-box state-box-error" role="alert">
            <p>{error}</p>
            <button type="button" className="secondary-button" onClick={() => void loadProducts()}>
              Retry
            </button>
          </div>
        ) : filtered.length === 0 ? (
          <EmptyState
            title={query.trim() ? "No matching catalogue products" : "No products recorded"}
            description={
              query.trim()
                ? `No product matched "${query.trim()}". Try searching by brand, pack size, or alias.`
                : "Seeded products will appear here when loaded in the shop database."
            }
          />
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Product</th>
                  <th>Brand</th>
                  <th>Pack / Unit</th>
                  <th className="num-col">MRP</th>
                  <th>Voice aliases</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((product) => (
                  <tr key={product.id}>
                    <td>
                      <strong>{product.canonical_name}</strong>
                      <small className="record-id">{product.id}</small>
                    </td>
                    <td>{product.brand || "—"}</td>
                    <td>
                      {product.pack_size} · {product.unit}
                    </td>
                    <td className="num-col">
                      <strong>{formatPaiseToRupees(product.mrp_paise)}</strong>
                    </td>
                    <td>
                      {product.aliases.length > 0 ? (
                        <div className="alias-list">
                          {product.aliases.map((alias) => (
                            <span key={alias} className="alias-chip">
                              {alias}
                            </span>
                          ))}
                        </div>
                      ) : (
                        <span className="muted-copy">—</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </section>
  );
}
