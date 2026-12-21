Tasques completades durant el cicle de desenvolupament actual

* Importar els tancaments de caixa d'Àgora i els saldos de les formes de pagament.
* Importar factures simplificades i abonaments com a comandes natives del TPV d'Odoo.
* Vincular les comandes importades a una sessió d'Odoo per cada tancament d'Àgora i tancar-la després de la importació.
* Aplicar el recàrrec d'equivalència només quan Àgora indica `ApplySurcharge` al client de la factura.
* Crear les comandes importades com a esborranys i marcar-les com a pagades mitjançant el flux de pagament natiu d'Odoo; restaurar les seqüències de comandes del TPV quan faltin.
* Ocultar i bloquejar l'obertura i el tancament manuals de les sessions del TPV d'Àgora des d'Odoo, i permetre que la integració gestioni les sessions d'importació.
* Importar les notes de preparació i els afegits com a comentaris a la línia principal de la comanda del TPV, mantenint de moment els imports dels afegits integrats al producte principal.
* Crear massivament els articles pendents a Odoo i sincronitzar els articles vinculats des de la pantalla de mapatge d'Àgora.
* Compartir connexions d'Àgora entre configuracions de TPV d'Odoo, permetre diversos terminals per configuració, compartir els catàlegs per connexió i importar els tancaments per terminal assignat.

Versió 16.0.1.0.0

* Mostrar a la fitxa dels productes d'Àgora si estan vinculats.
* Polir la interfície (logotip, ajudes en pantalla, etc.).
* Afegir fitxers de proves.

Versió 16.0.2.0.0

* Gestionar les talles, els formats i els afegits dels articles.
* Importar els afegits com a línies independents de comanda del TPV d'Odoo, conservant la identitat del producte i dels impostos de cada afegit.
* Exportar productes.
* Importar clients i contactes.
* Importar factures.
* Exportar clients.

Versió 16.0.3.0.0

* Integrar amb ACMS.
* Integrar amb B10-PMS.
* Gestionar l'estoc.
