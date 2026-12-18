# Changelog

## 1.0.1.0.0

### Agora Configuration

- Created an installable Odoo 16 module with a dependency on `point_of_sale`.
- Added a flag to identify an Agora POS and API URL and token fields, visible only to administrators.
- Added API connection testing and validation to prevent assigning the same Agora connection to more than one POS.
- Hid standard POS options on Agora POS configurations while keeping Odoo payment methods available for mappings.
- Hid and disabled opening or closing Agora POS sessions from Odoo; import sessions are controlled by the integration.

### Imports and mappings

- Added import and mapping of Agora taxes to Odoo sales taxes, including VAT and the equivalence surcharge.
- Added import of families and mapping to Odoo POS categories, with an option to create categories and preserve family hierarchy.
- Added import of pricelists and mapping to Odoo pricelists, with currency validation and preservation of whether Agora prices include VAT.
- Added the “Import” and “Update” flows for tax, family, and pricelist catalogs. Import resets local records and mappings; Update applies Agora changes and preserves mappings for records that still exist.
- Added import of payment methods and one-to-one mapping to Odoo methods enabled on the same POS. The fixed “1 – Cash” method is included if the API omits it. Update preserves mappings and flags methods no longer returned by Agora for review.
- Added a wizard to create and map an Odoo payment method, with payment type and journal selection where applicable.

### Products

- Added import of Agora products and mapping to Odoo products, with an option to create a product if it does not exist.
- Products are handled as simple products with one variant. Sizes, colors, additional formats, and menus are identified as unsupported cases.
- Imported family and tax data are linked to the product; only the Odoo VAT tax is assigned to product taxes. The equivalence surcharge is used when calculating pricelist prices.
- Applied the `StockControlMode` rule: value 0 creates a consumable, while other values create a storable product. If Agora omits the field, an existing product type is left unchanged and a new product is created as a consumable.
- Added synchronization of imported prices with mapped Odoo pricelists. Products without an Agora price can be imported without a price or pricelist and are not left pending for that reason.
- Products archived in Agora do not cause the Odoo product to be deleted or modified; manually deleting an imported record is limited to products without an Odoo mapping.

### Sales and cash register sessions

- Added import and update of closed Agora POS closeouts, including opening, expected, and actual balances by payment method.
- Added staging and import of simplified invoices and simplified refunds as native Odoo POS orders, with source invoice references and idempotent retry handling.
- Added one Odoo import session per Agora closeout. These sessions post on the Agora business day and do not create stock moves or cash difference entries from the source closeout balances.
- Applied the equivalence surcharge only when the invoice customer has `Customer.ApplySurcharge` enabled; the tax's `SurchargeRate` alone does not mean the surcharge was charged.
- Created imported orders in draft and transitioned them to paid with Odoo's native payment validation, after ensuring the POS order sequences exist.
- Imported Agora preparation notes and add-ons as comments on the main POS order line. Add-on amounts and taxes use the main product line until separate add-on product lines are implemented in a later version.
- Added validation for product, VAT, surcharge, and payment method mappings. Unsupported invoice contents remain visible with an error and do not create a partial Odoo order.
- Notify Agora when invoices have been imported successfully; retries include documents already marked processed so a failed local transaction can be recovered.
- Standard invoices and refunds remain outside this import and are planned for a later version.

### Validation and tests

- Added access, company, and mapping consistency validations for catalogs.
- Added tests for Agora POS configuration and connection testing.

### Documentation and localization

- Added a brief English module overview to the README and kept the roadmap and changelog in English.
- Set English as the source language and added Catalan and Spanish translation catalogs.
- Added the Odoo 16 PO metadata and source references required to load Catalan and Spanish translations in the web client.
