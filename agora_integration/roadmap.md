Completed in the current development cycle

* Import closed Agora cash register sessions and their payment balances.
* Import simplified invoices and refunds as native Odoo POS orders.
* Link imported orders to one Odoo session per Agora closeout and close it after import.
* Apply the equivalence surcharge only when Agora marks the invoice customer with `ApplySurcharge`.
* Create imported orders as drafts and mark them paid through Odoo's native payment flow; restore missing POS order sequences when needed.
* Hide and block manual opening and closing of Agora POS sessions from Odoo while allowing the integration to manage import sessions.
* Import preparation notes and add-ons as comments on the main POS order line, keeping add-on amounts combined with the main product for now.

Version 16.0.1.0.0

* Poder Crear articles massivament
* Mostrar informació a la fitxa dels productes de agora si estan mapejats.
* UI polish (logo, on-screen help, etc.)
* Support for multiple terminals
* Test files

Version 16.0.2.0.0

* Manage product sizes, formats, add-ons, etc.
* Import add-ons as separate Odoo POS product lines, preserving each add-on's product and tax identity.
* Product export
* Import customers and contacts
* Invoice import
* Customer export

Version 16.0.3.0.0

* ACMS integration
* B10-PMS integration
* Inventory management
