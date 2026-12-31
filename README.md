# Integració del TPV amb Àgora

Integració per a **Odoo 16** que importa catàlegs i vendes d’Àgora al punt de venda d’Odoo. La versió actual és **16.0.2.4.2** i depèn de `product`, `point_of_sale`, `mrp` i `pos_hr`.

## Funcionalitats

- Comprovació de la connexió amb l’API d’Àgora.
- Importació i vinculació d’impostos, famílies, tarifes i formes de pagament.
- Importació de clients d’Àgora i mapatge amb contactes d’Odoo, amb opció de crear els contactes pendents.
- Importació de venedors d’Àgora i mapatge amb empleats d’Odoo per punt de venda.
- Importació i vinculació d’articles i menús com a articles únics, així com formats de venda amb productes de format, BoM Kit i preus per tarifa.
- Importació de talles i colors i creació de variants d’Odoo a partir de totes les combinacions disponibles.
- Creació massiva i sincronització de productes principals, formats, BoM Kit i tarifes d’Odoo.
- Importació de tancaments de caixa, saldos per forma de pagament, factures simplificades i abonaments com a comandes natives del TPV d’Odoo.
- Importació del número de lot de cada línia de venda com a nota de client.
- Pestanyes amb informació d’Àgora a les fitxes dels productes i contactes d’Odoo.
- Atribució de cada venda importada a l’empleat mapat al venedor d’Àgora de la factura.

## Requisits i instal·lació

- Odoo 16 amb el mòdul `point_of_sale`.
- El mòdul `product` i la funció nativa de variants de producte; la integració activa aquesta funció per als usuaris interns.
- Mòdul `mrp` per gestionar les llistes de materials de tipus Kit.
- Mòdul `pos_hr` per activar Multiempleats per sessió i associar empleats a les vendes.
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
5. Importar els clients i mapar-los amb contactes d’Odoo o crear els contactes que falten.
6. Importar els empleats i mapar cada venedor d’Àgora amb un empleat d’Odoo.
7. Si la sessió ha de permetre canviar de venedor, activa **Multi Employees per Session** a la configuració del TPV. Pots limitar quins empleats hi poden entrar; si no n’especifiques cap, Odoo permet l’accés a tots els empleats de l’empresa.
8. Obre el TPV d’Àgora a **Punt de venda → Configuració → Punts de venda** i selecciona atributs d’Odoo diferents per a talles i colors al bloc **Product Variants**. Després importa els articles i crea els productes pendents o sincronitza els productes vinculats.
9. Importar els tancaments d’una data de negoci i, des de cada tancament, importar les factures simplificades i els abonaments.

Als catàlegs d’impostos, famílies, tarifes i formes de pagament, **Importar** recrea els registres locals i elimina les vinculacions; **Actualitzar** aplica els canvis d’Àgora i conserva les vinculacions que encara corresponen a registres existents.

La importació de clients actualitza la còpia de les dades d’Àgora i conserva els mapatges existents. No sobreescriu les dades del contacte d’Odoo. El mateix contacte d’Odoo es pot vincular a clients d’Àgora de diversos punts de venda.

La importació de venedors conserva els mapatges amb empleats d’Odoo. Cada mapatge pertany a un punt de venda, de manera que un empleat es pot reutilitzar en diversos punts de venda. Les vendes es vinculen segons el `User.Id` general de la factura; no s’assignen empleats a les línies.

La pantalla **Àgora → Sizes and Colors** mostra els valors importats juntament amb els articles; és normal que sigui buida abans de la primera importació. No s’hi fan els mapatges manualment: els valors que falten es creen als atributs d’Odoo triats a la configuració del TPV. Si importes abans de triar els atributs, les files s’importen però la columna **Odoo Attribute Value** queda buida; configura els atributs i torna a importar per completar l’enllaç. Cada combinació talla × color es representa amb una variant del producte. Els codis de barres associats a una combinació s’assignen a la variant corresponent. Una plantilla no pot superar les 1000 variants i els atributs seleccionats han de tenir activada la creació immediata de variants.

## Abast i limitacions

- Només s’importen tancaments tancats a Àgora. Odoo no pot obrir ni tancar sessions dels TPV gestionats per Àgora.
- Els articles amb formats es creen com un producte principal emmagatzemable, no venible i comprable, i un producte consumible venible per cada format. Cada format té una BoM Kit amb el ratio d’Àgora i els seus preus per tarifa.
- Els menús s’importen com a articles únics amb els seus preus per tarifa; els grups i la composició del menú no s’importen.
- Les vendes de menús creen una línia de capçalera amb el preu del menú i línies pels plats triats, a zero o amb el recàrrec del plat. Es conserva el grup del menú a la nota de cada plat.
- Els articles amb talles/colors es mapen a una plantilla d’Odoo. Àgora no permet combinar talles/colors amb formats addicionals de venda; les línies de venda han d’incloure els identificadors de talla/color per resoldre la variant.
- Les notes de venda es conserven a Customer Note. Cada afegit apareix com una línia de comentari independent; els imports i impostos continuen integrats a la línia del producte principal.
- Els tiquets importats no generen moviments d’estoc. Els saldos del tancament es mostren sense crear assentaments per ajustar diferències de caixa.
- Si una línia d’Àgora inclou `LotNumber`, el número es conserva a la nota de client de la línia. Encara no es creen ni es vinculen lots d’Odoo ni es fan moviments d’estoc.
- Si una factura d’Àgora té client, el seu `Customer.Id` ha d’estar importat i mapat per al mateix TPV; si no, la factura queda amb error i es pot reintentar un cop resolt el mapatge. Les factures sense client s’importen sense contacte associat.
- Si una factura d’Àgora té venedor, el seu `User.Id` ha d’estar importat i mapat per al mateix TPV; si no, la factura queda amb error i es pot reintentar un cop resolt el mapatge. Les factures sense venedor s’importen sense empleat associat.
- Els mètodes de pagament `pay_later` requereixen un client mapat. Els mètodes que fan servir transaccions dividides encara no s’admeten.
- La importació de factures ordinàries i abonaments ordinaris queda per a una versió futura.

## Roadmap

Les properes versions preveuen importar factures ordinàries i abonaments ordinaris i traçabilitat; definir una gestió dels afegits compatible amb l’estoc i l’exportació; exportar clients i productes; gestionar estoc; i integrar-se amb ACMS i B10-PMS. El detall de les tasques és a [agora_integration/roadmap.md](agora_integration/roadmap.md).

## Autoria i llicència

- **Autor:** Batista10
- **Llicència:** [GNU AGPL v3](LICENSE)
