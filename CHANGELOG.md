# Changelog

## 16.0.2.3.0 — Importació de venedors d’Àgora

- Importació i actualització de venedors d’Àgora i mapatge per punt de venda amb empleats d’Odoo.
- Activació de **Multi Employees per Session** i configuració dels empleats permesos des de la fitxa del TPV d’Àgora.
- Les factures simplificades i els abonaments assignen l’empleat segons el `User.Id` general de la factura. Els identificadors de venedor de les línies s’ignoren.
- Pestanya Àgora a la fitxa de l’empleat amb els mapatges associats.
- Afegida la dependència `pos_hr`.

## 16.0.2.2.0 — Importació de clients d’Àgora

- Importació i actualització de clients d’Àgora, incloses les dades fiscals, de contacte, els clients principals, els grups de TPV i les promocions.
- Mapatge per punt de venda amb contactes d’Odoo. Un mateix contacte es pot reutilitzar en diversos punts de venda.
- Creació individual o massiva de contactes d’Odoo, mantenint la jerarquia de clients i mostrant els mapatges a la pestanya Àgora del contacte.
- Les factures amb client assignen el contacte mapat a la comanda del TPV; les factures sense client continuen sense contacte associat.
- Els mètodes de pagament `pay_later` s’admeten quan la factura té un contacte mapat.

## 16.0.2.1.0 — Importació de vendes de menús

- Les línies `MenuHeader` s’importen com el producte menú i conserven el preu de la capçalera.
- Les línies `MenuItem` s’importen com els articles triats, amb l’import exportat per Àgora, inclosos els plats a zero o amb recàrrec.
- Es valida l’enllaç `ParentIndex` i es conserva el grup del menú a la nota de la línia.
- Els imports per línia continuen subjectes a la verificació dels impostos i del total de la factura.

## 16.0.2.0.1 — Correcció de formats de venda

- Només els articles amb formats addicionals exportats per Àgora es tracten com a articles amb formats.
- La migració restaura la sincronització i els preus dels articles simples afectats per la classificació anterior.

## 16.0.2.0.0 — Formats de venda

- Importació i sincronització dels formats d’Àgora com a productes Odoo independents.
- Producte principal emmagatzemable i comprable; productes de format consumibles, venibles i no comprables.
- Creació i actualització de BoM Kit amb ratios d’Àgora i preus de cada format per tarifa.
- Importació de tiquets amb la resolució del producte segons `ProductId` i `SaleFormatId`.

## 16.0.1.0.0 — Primera versió funcional

- Configuració segura de la connexió Àgora per TPV, amb comprovació de connexió i gestió de sessions exclusiva d’Àgora.
- Importació i mapatge d’impostos, famílies, tarifes i formes de pagament.
- Importació, creació i sincronització de productes simples, inclosos els preus per tarifa.
- Importació de tancaments de caixa, factures simplificades i abonaments com a comandes natives del TPV d’Odoo.
- Documentació del mòdul, permisos i proves automatitzades dels fluxos principals.
