# Changelog

## 1.0.1.0.0

### Configuració d'Àgora

- Creat el mòdul instal·lable per a Odoo 16 amb dependència de `point_of_sale`.
- Afegida la marca per identificar un POS d'Àgora i els camps d'URL i token de l'API, visibles només per a administradors.
- Afegida la comprovació de connexió amb l'API i la validació perquè una mateixa connexió d'Àgora no es pugui assignar a més d'un POS.
- Ocultes les opcions estàndard del POS per als POS d'Àgora, mantenint-hi les formes de pagament d'Odoo que es fan servir als mappings.
- Ocultada i bloquejada l'obertura del POS d'Àgora des d'Odoo.

### Importacions i mappings

- Afegida la importació i el mapping d'impostos d'Àgora amb impostos de venda d'Odoo, incloent-hi l'IVA i el recàrrec d'equivalència.
- Afegida la importació de famílies i el mapping amb categories del TPV d'Odoo, amb opció de crear-hi la categoria i mantenir la jerarquia de famílies.
- Afegida la importació de tarifes i el mapping amb llistes de preus d'Odoo, validant-ne la moneda i conservant si els preus d'Àgora inclouen l'IVA.
- Afegits els fluxos «Importar» i «Actualitzar» per als catàlegs d'impostos, famílies i tarifes. Importar reinicia els registres i mappings locals; Actualitzar incorpora els canvis d'Àgora i conserva els mappings dels registres que continuen existint.
- Afegida la importació de formes de pagament i el mapping un a un amb formes d'Odoo habilitades al mateix POS. També s'hi inclou la forma fixa «1 – Efectiu» si l'API no la retorna. Actualitzar conserva els mappings i marca les altres formes que ja no retorni Àgora per revisar-les.
- Afegit un assistent per crear una forma de pagament d'Odoo i mapar-la, triant el tipus i el diari quan correspongui.

### Articles

- Afegida la importació d'articles d'Àgora i el mapping amb productes d'Odoo, amb opció de crear el producte si encara no existeix.
- Els articles es gestionen com a productes simples amb una sola variant. Les talles, els colors, els formats addicionals i els menús queden identificats com a casos no gestionats.
- La família i l'impost importats s'associen al producte; només l'IVA d'Odoo s'assigna als impostos del producte. El recàrrec d'equivalència s'utilitza en el càlcul dels preus de les tarifes.
- Aplicada la regla de `StockControlMode`: el valor 0 crea un consumible i els altres valors creen un producte emmagatzemable. Si Àgora no retorna el camp, no es canvia el tipus d'un producte existent i un article nou es crea com a consumible.
- Afegida la sincronització dels preus importats amb les tarifes d'Odoo mapejades. Els articles sense preu a Àgora es poden importar sense preu ni tarifa i no queden pendents per aquest motiu.
- Els articles donats de baixa a Àgora no provoquen l'esborrat ni la modificació del producte d'Odoo; l'esborrat manual del registre importat es limita als articles sense mapping.

### Validacions i proves

- Afegides validacions d'accés, empresa i coherència dels mappings dels catàlegs.
- Afegides proves per a la configuració del POS d'Àgora i la comprovació de connexió.
