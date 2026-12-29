# Integració del TPV amb Àgora

Integració per a **Odoo 16** que importa catàlegs i vendes d’Àgora al punt de venda d’Odoo. La versió actual és **16.0.2.1.0** i depèn de `point_of_sale` i `mrp`.

## Funcionalitats

- Comprovació de la connexió amb l’API d’Àgora.
- Importació i vinculació d’impostos, famílies, tarifes i formes de pagament.
- Importació i vinculació d’articles i menús com a articles únics, així com formats de venda amb productes de format, BoM Kit i preus per tarifa.
- Creació massiva i sincronització de productes principals, formats, BoM Kit i tarifes d’Odoo.
- Importació de tancaments de caixa, saldos per forma de pagament, factures simplificades i abonaments com a comandes natives del TPV d’Odoo.
- Pestanya amb informació d’Àgora a la fitxa del producte d’Odoo.

## Requisits i instal·lació

- Odoo 16 amb el mòdul `point_of_sale`.
- Mòdul `mrp` per gestionar les llistes de materials de tipus Kit.
- Servei API d’Àgora accessible i token vàlid.

Col·loca el mòdul en una ruta d’addons carregada per Odoo, actualitza la llista d’aplicacions i instal·la **Agora POS Integration**. Des de línia d’ordres també es pot instal·lar o actualitzar amb:

```bash
odoo-bin -d <base_de_dades> -i agora_integration
odoo-bin -d <base_de_dades> -u agora_integration
```

## Configuració

1. Ves a **Punt de venda → Configuració → Punts de venda** i obre el TPV que representarà la instal·lació d’Àgora.
2. Activa l’opció d’integració d’Àgora.
3. Com a administrador, introdueix la URL base de l’API i el token i prem **Test Connection**.

La URL i el token només són visibles per als administradors. Els responsables de TPV poden executar les importacions sense veure les credencials. Una mateixa URL i token només es poden assignar a un TPV d’Odoo; aquesta configuració importa les dades comunes i els terminals de la instal·lació d’Àgora.

## Ús

Les eines són al menú **Punt de venda → Àgora**. El flux recomanat és:

1. Importar i vincular impostos.
2. Importar i vincular famílies amb categories del TPV d’Odoo.
3. Importar i vincular tarifes amb llistes de preus d’Odoo.
4. Importar i vincular formes de pagament amb formes habilitades al TPV.
5. Importar els articles; després crear els productes pendents o sincronitzar els productes vinculats.
6. Importar els tancaments d’una data de negoci i, des de cada tancament, importar les factures simplificades i els abonaments.

Als catàlegs d’impostos, famílies, tarifes i formes de pagament, **Importar** recrea els registres locals i elimina les vinculacions; **Actualitzar** aplica els canvis d’Àgora i conserva les vinculacions que encara corresponen a registres existents.

## Abast i limitacions

- Només s’importen tancaments tancats a Àgora. Odoo no pot obrir ni tancar sessions dels TPV gestionats per Àgora.
- Els articles amb formats es creen com un producte principal emmagatzemable, no venible i comprable, i un producte consumible venible per cada format. Cada format té una BoM Kit amb el ratio d’Àgora i els seus preus per tarifa.
- Els menús s’importen com a articles únics amb els seus preus per tarifa; els grups i la composició del menú no s’importen.
- Les vendes de menús creen una línia de capçalera amb el preu del menú i línies pels plats triats, a zero o amb el recàrrec del plat. Es conserva el grup del menú a la nota de cada plat.
- Els articles amb talles/colors no es gestionen com a productes independents.
- Les notes de venda es conserven a Customer Note. Cada afegit apareix com una línia de comentari independent; els imports i impostos continuen integrats a la línia del producte principal.
- Els tiquets importats no generen moviments d’estoc. Els saldos del tancament es mostren sense crear assentaments per ajustar diferències de caixa.
- La importació de factures ordinàries i abonaments ordinaris queda per a una versió futura.

## Roadmap

Les properes versions preveuen gestionar talles; definir una gestió dels afegits compatible amb l’estoc i l’exportació; exportar productes; importar clients, contactes i factures; gestionar estoc; i integrar-se amb ACMS i B10-PMS. El detall de les tasques és a [agora_integration/roadmap.md](agora_integration/roadmap.md).

## Autoria i llicència

- **Autor:** Batista10
- **Llicència:** [GNU AGPL v3](LICENSE)
