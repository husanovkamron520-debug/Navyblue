# Retail Full Workspace — Technical Plan

Status: implementation on `feature/retail-full-workspace`; PR #106 is open and not deployed.
Target: mobile-first clothing retail workspace for UZS, with cash/card sales, multiple staff roles, and Retail-only operational/financial analytics.

## Confirmed decisions
- Multiple users per company with role-based access.
- Payment methods: cash and card.
- Full sales, product, inventory and financial analytics.
- Retail mode is separate from Supply Chain mode and data.
- No production deployment or production data edits as part of this branch.

## Navigation
1. Dashboard — today's sales, transactions, stock and payment mix.
2. Sales — multi-line cart, discount, cash/card payment, transaction history and returns.
3. Products — catalog, model grouping, SKU variants, color, size, unit, price and cost.
4. Stock — opening count, receipts and stock movements.
5. Analytics — sales trends, best sellers, variant demand, slow-moving stock and finance.
6. Reports — currently a workspace destination; complete date-filtered Retail exports remain outstanding.

## Role model
- owner: full access and company administration.
- admin: operational access and staff invitations, subject to owner-only restrictions.
- warehouse: catalog and stock management.
- sales: read product availability and create sales/returns; cannot edit catalog or stock.
- viewer: read-only access.
- Server-side permission checks are authoritative; hiding UI controls is only a usability measure.
- `sales` is least-privilege: `inventory.read`, `retail.sales.write`, `reports.read`.

## Payment and accounting rules
- New sales persist exactly one payment method: `cash` or `card`.
- Historical sales without a recorded payment method are classified as `unknown`, never assumed to be cash.
- Gross sales, discounts, returns and net sales are separate measures.
- Net sales deduct returned line value.
- Gross profit/margin are shown only when cost coverage is complete; missing costs are not guessed.
- Dashboard day boundaries use Asia/Tashkent local time.

## Analytics definitions
- Net sales = completed Retail sale totals minus returned line value.
- Average ticket = net sales / completed Retail transactions.
- Inventory value uses on-hand quantity × known unit cost.
- Best sellers are ranked by quantity, then revenue.
- Variant demand groups sold quantities and revenue by color and size.
- Slow movers are identified using last sale date, with no-sale history shown distinctly.
- Retail metrics exclude Supply Chain-only SKUs.

## Data integrity and persistence
- Reuse the existing company-scoped versioned snapshot and compare-and-swap commit.
- Every write carries an expected version and idempotency operation ID.
- Company and actor context are derived server-side; browser-supplied company IDs or roles are not authorization.
- Dashboard/analytics derive from the full tenant snapshot, not only recent-sales rows.
- No Supply Chain product records or tenant snapshots are modified by Retail-specific operations.

## Implemented on this branch
- Cash/card payment method saved on new sales; historical unknown payments remain unknown.
- Dashboard aggregates for today/all-time revenue, discounts, returns, net sales, stock, payment totals, best sellers and daily trends.
- Variant color/size demand and slow-mover datasets.
- Cost of goods sold and gross profit only when cost coverage is complete.
- Retail-specific mobile navigation and Dashboard/Analytics screens.
- Stock CSV export.
- Least-privilege `sales` role plus SQL migration for role constraints and invite validation.
- Existing invite creation/redemption flow is available; staff listing, revoke and suspend controls are not yet implemented.
- Tests cover sales, payments, returns, dashboard metrics, variants, slow movers, and Retail/Supply Chain SKU isolation.

## Remaining before production rollout
1. Complete and pass all latest CI checks, including mobile browser and tenant isolation.
2. Finish staff management: list members, change eligible roles, revoke/suspend access, and test server-side authorization.
3. Add Retail report date filters and appropriate CSV/Excel/PDF exports.
4. Review the role migration against the live Supabase schema; apply only after explicit production approval.
5. Complete mobile and tenant-isolation regression review.
6. Deploy only after explicit production approval, then verify real save/reload and multi-user concurrency without touching existing Supply Chain data.
