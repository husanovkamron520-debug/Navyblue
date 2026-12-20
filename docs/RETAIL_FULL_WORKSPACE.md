# Retail Full Workspace — Technical Plan

Status: implementation in progress on `feature/retail-full-workspace`.
Target: mobile-first clothing retail workspace; UZS; cash and card payments; multiple staff roles; full sales, product, stock and financial analytics.

## Decisions confirmed
- Multiple users per company with role-based access.
- Payment methods: cash and card.
- Analytics scope: full operational, product, inventory and financial analysis.
- Retail remains isolated from Supply Chain business mode and data.
- No production deploy or production data edits as part of this branch.

## Navigation
Retail workspace uses six internal destinations:
1. Dashboard — today's sales, transactions, active SKUs, inventory cost value, cash/card mix and low-stock warnings.
2. Sales — multi-line cart, discount, cash/card payment, transaction history and returns.
3. Products — catalog, model grouping, SKU variants, color, size, physical unit, price and cost.
4. Stock — one-time opening count, receipts, stock corrections, stock movement history and low-stock review.
5. Analytics — sales trend, top/slow sellers, category/variant demand, inventory ageing/turnover and financial metrics.
6. Reports — date-filtered summaries and CSV/Excel/PDF exports.

## Role model
- owner: full access and company administration.
- admin: operational access and staff invitations, except owner-only actions.
- warehouse: catalog and stock management; no sales/payment reporting changes.
- sales: read product availability, create sales and returns, read permitted sales reports; cannot edit catalog, opening stock or receipts.
- viewer: read-only access.
- Role authorization is enforced server-side using live membership lookup; hiding UI controls is only a usability measure.

The `sales` role is intentionally least-privilege: `inventory.read`, `retail.sales.write`, and `reports.read`. The new SQL migration extends role constraints and invitation validation without changing existing memberships.

## Payment and accounting rules
- A sale records exactly one payment method: `cash` or `card`.
- Sale totals are persisted in the tenant snapshot with the payment method.
- Gross sales, discounts, returns and net sales are separate measures.
- Net sales deduct returned value; returns must reference original sale lines.
- Gross margin is shown only when cost data is available. Missing cost is never guessed.
- Cash/card breakdown is based on completed sale payment method; later refund handling must be separately represented before calling it cash received.
- Stock value uses SKU on-hand quantity multiplied by the stored unit cost; the valuation method is disclosed.

## Analytics definitions
- Net sales = completed sale totals minus returned line value.
- Average ticket = net sales / completed transaction count (clearly labelled as a simple average).
- Inventory value = sum(on-hand quantity × unit cost) for active Retail SKUs with known cost.
- Low stock = on-hand quantity at or below a configured reorder point; SKUs with no reorder point are not classified as low.
- Best sellers are ranked by units sold, with revenue as a tie-breaker.
- All charts must use the same selected date range and tenant scope.
- Daily and monthly boundaries must use Asia/Tashkent local time.
- Historical data must remain immutable; corrections are new audited operations.

## Data integrity and persistence
- Reuse the existing company-scoped versioned snapshot and compare-and-swap commit.
- Every write carries expected version and idempotency operation ID.
- Reads and writes are always scoped by authenticated company context.
- Do not accept company ID or role as authorization from browser payload.
- Dashboard and analytics derive from the full snapshot, not the limited recent-sales list.
- Preserve Supply Chain product records and all existing tenant snapshots.
- Before rollout, verify save/reload, cross-user concurrency, duplicate submission, tenant isolation and Supply Chain regression.

## Implementation sequence
1. Backend payment method, dashboard/analytics aggregate payload and least-privilege sales role. (Current branch foundation.)
2. Retail mobile navigation and dashboard/analytics/report screens.
3. Date filters, category and variant performance, stock turnover/ageing, cost coverage and margin calculations.
4. Staff management UX with role descriptions and revocation/suspension controls.
5. Export formats and end-to-end phone browser tests.
6. Full regression/security review; draft PR review; apply SQL migration and deploy only after explicit approval.

## Current branch implementation
- Adds cash/card payment method to each new Retail sale.
- Adds full-snapshot dashboard aggregates for today, all-time sales, stock, payment totals, best sellers and daily trends.
- Deducts returned sale-line value from net sales.
- Adds the least-privilege `sales` role and uses `retail.sales.write` for sale/return endpoints.
- Adds a SQL migration for role constraints and invite RPC validation.
- Adds Retail internal navigation, dashboard/analytics/report placeholders, and stock CSV export.

## Not yet complete
- Existing historical sales have no payment method and are currently classified as cash for backward-compatible reporting; this must be labelled as legacy/unknown in the final UI rather than treated as verified cash.
- Time-zone aware Asia/Tashkent aggregation and date-range filters still need implementation.
- Gross margin, category analytics, slow movers, size/color demand, stock turnover and full report exports still need implementation.
- Staff invite/revoke/suspend flow needs retail-focused labels and tests.
- Full mobile browser and tenant-isolation regression tests remain a delivery gate.
