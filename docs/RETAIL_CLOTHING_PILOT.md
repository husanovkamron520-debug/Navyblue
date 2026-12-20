# Retail Clothing Pilot — Implementation Specification

Status: implementation branch; not deployed.
Branch: `feature/retail-clothing-pilot`
Base: `main`
Pilot currency: UZS
Primary device: mobile phone
Sales capture: one sale per transaction
Opening stock: physical inventory count

## Product goal

Replace the paper sales ledger for one mixed-clothing retail shop with a simple phone-first workflow. The pilot must preserve the existing Supply Chain module and tenant boundaries. It is not a separate fork and must not change production data during development.

## Scope for the first pilot

1. Product catalog with optional variant dimensions (color and size).
2. SKU-level stock balances. Size values are strings (examples: S, M, L, XL, 2XL, 38, 40, 44); they are never physical units or quantities.
3. Mobile sales flow: select product, select available variant, enter quantity, confirm price, record sale.
4. Atomic stock decrement and immutable movement history for each completed sale.
5. Opening inventory workflow with counted quantities per SKU/variant and a review/confirmation step.
6. Explicit returns linked to original sale lines; returns cannot exceed the unreturned quantity.
7. Basic daily sales and current stock reports.

## Data model and compatibility

The existing Supply Chain snapshot and persistence model is the initial integration point. Do not introduce parallel retail tables or migrations until the current snapshot, tenant storage, and permissions have been reviewed and a clear need is demonstrated.

Reuse the flexible catalog/variant work from PR #97 only after reviewing its diff against the current main branch. PR #97 is a draft and is not merged; do not merge it wholesale or assume it is production-ready.

Required product metadata:
- `parent_sku`: optional grouping key for a style/model.
- `variant_color`: optional text.
- `variant_size`: optional text; preserve literal values such as `40` and `XL`.
- `variant_label`: display-only label.
- `unit`: physical stock unit, normally `dona` or `juft` for clothing/shoes; distinct from size.
- `quantity`: stock for this exact SKU/variant.
- `unit_cost` and `selling_price`: UZS amounts.

A product may have no color or size variants. Do not generate impossible color-size combinations.

## Sale lifecycle

A sale is committed as one atomic operation:
- Validate authenticated tenant and inventory-write permission.
- Validate each SKU belongs to the active tenant.
- Validate positive integer quantity and sufficient available stock.
- Validate selling price is non-negative and use the confirmed transaction price.
- Create sale header and line items with stable IDs.
- Decrement only the exact SKU quantities.
- Append one outbound stock movement per line with the sale ID.
- Use expected snapshot version plus idempotency key to prevent duplicate sales.
- If any line fails validation, leave the entire snapshot unchanged.

Completed sales are not edited or deleted to simulate returns. Corrections use explicit return or reversal operations with an audit trail.

## Opening inventory lifecycle

- Enter physical counted stock per exact SKU/variant.
- Preview totals and flag missing SKU, duplicate SKU, negative quantities, and missing cost/price.
- Confirm opening stock once, recording opening movements.
- Repeated submission must be idempotent; no duplicate opening movements.
- Do not import old sales history unless explicitly requested.

## Returns

- Return references the original sale and sale line.
- Cumulative returned quantity cannot exceed sold quantity.
- Record return reason and condition (resalable / damaged).
- Only resalable units return to available stock; damaged units are tracked separately or excluded from available quantity.
- Preserve the original sale and movement history.

## Permissions and isolation

- All reads and writes must be scoped to the authenticated company context.
- Never trust a client-supplied company ID or role as authorization.
- Enforce the existing tenant permission model on the server.
- No client-side Supabase service key.
- Keep the existing Supply Chain and other tenant data isolated.

## Mobile UX

Primary navigation: Asosiy, Sotuv, Ombor, Hisobot, Boshqa.
Use concise Uzbek labels and large touch targets. The common sale should require as few steps as possible. Search by product name or SKU. Show available variants and stock before confirmation. Display UZS with readable thousands separators.

## Reports

- Daily sales: transaction count, item count, gross sales, discounts, returns, net sales.
- Stock: available quantity by SKU/variant.
- Margin: only when unit cost is present; do not equate revenue with profit.
- Missing cost/price must be visible as incomplete data, not silently estimated.

## Implemented pilot foundation

- Tenant-only Retail profile activation; only the live owner/admin role can enable it.
- SKU-level product creation with optional color and size; size is stored as text.
- Retail SKU isolation via the `retail_item` marker. Existing Supply Chain stock is excluded from Retail catalog, sales, returns and opening counts.
- One-time full opening count: every Retail SKU must be counted, including zero-stock variants.
- Multi-line sale cart, atomic stock decrement and movement history.
- Stock receiving with moving-average unit cost (AVCO).
- Returns linked to the original sale line; resalable returns restore only the matching SKU, damaged returns do not increase available stock.
- Recent sales and remaining returnable quantities are exposed to the mobile screen.
- All writes go through the existing tenant snapshot CAS and idempotency mechanism.

## Current pilot limitations

- No cash/card/payment-method split or customer CRM yet.
- No supplier purchase-order workflow in the Retail screen; stock is received through a direct stock-in operation.
- No daily financial dashboard, export, or AI advice yet.
- Historical notebook entries are not migrated; opening inventory establishes the starting point.
- This is a draft implementation on an isolated branch. It has not been merged or deployed.

## Non-goals for v1

- AI purchasing recommendations.
- Customer CRM and loyalty.
- Multi-location stock transfers.
- Supplier automation.
- Full historical ledger digitization.
- Production deployment.

## Required tests

- Sale decrements only the selected color/size SKU.
- Sale rejects insufficient stock and invalid quantities.
- Multi-line sale is all-or-nothing.
- Concurrent sale cannot oversell the same stock.
- Duplicate request is idempotent.
- Return cannot exceed the original sold quantity.
- Resalable return restores only the exact SKU; damaged return does not increase available stock.
- Opening inventory cannot be applied twice.
- Tenant A cannot read or mutate Tenant B data.
- Existing Supply Chain regression suite remains green.
- Mobile browser tests cover the complete sale and opening-stock flows.

## Delivery gates

1. Review current main and PR #97 implementation against this specification.
2. Implement backend domain operations and tests on this branch.
3. Implement phone-first UI and browser tests.
4. Run all relevant regression and security checks.
5. Open a draft PR for review.
6. Do not merge, deploy, or mutate production without explicit approval.
