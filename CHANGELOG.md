# Changelog

## 1.0.1.0.0

### Configuració d'Àgora

- Creat un mòdul instal·lable per a Odoo 16 amb dependència de `point_of_sale`.
- Afegida una opció per identificar un TPV d'Àgora i els camps de l'URL de l'API i del token, visibles només per als administradors.
- Afegida la comprovació de connexió amb l'API i la validació perquè una mateixa connexió d'Àgora no es pugui assignar a més d'un TPV.
- Ocultes les opcions estàndard dels TPV d'Àgora, mantenint disponibles les formes de pagament d'Odoo per vincular-les.
- Ocultada i desactivada l'obertura i el tancament de sessions del TPV d'Àgora des d'Odoo; la integració gestiona les sessions d'importació.

### Importacions i vinculacions

- Afegida la importació d'impostos d'Àgora i la seva vinculació amb els impostos de venda d'Odoo, incloent-hi l'IVA i el recàrrec d'equivalència.
- Afegida la importació de famílies i la seva vinculació amb les categories del TPV d'Odoo, amb l'opció de crear categories i mantenir la jerarquia de famílies.
- Afegida la importació de tarifes i la seva vinculació amb les llistes de preus d'Odoo, validant-ne la moneda i conservant si els preus d'Àgora inclouen l'IVA.
- Afegits els fluxos «Importar» i «Actualitzar» per als catàlegs d'impostos, famílies i tarifes. «Importar» reinicia els registres i les vinculacions locals; «Actualitzar» aplica els canvis d'Àgora i conserva les vinculacions dels registres que encara existeixen.
- Afegida la importació de formes de pagament i la seva vinculació un a un amb les formes d'Odoo habilitades al mateix TPV. S'hi inclou la forma fixa «1 – Efectiu» si l'API no la retorna. «Actualitzar» conserva les vinculacions i marca per revisar les formes que Àgora ja no retorna.
- Afegit un assistent per crear i vincular una forma de pagament d'Odoo, amb la tria del tipus i del diari quan correspongui.

### Productes

- Afegida la importació de productes d'Àgora i la seva vinculació amb productes d'Odoo, amb l'opció de crear el producte si encara no existeix.
- Els productes es gestionen com a productes simples amb una sola variant. Les talles, els colors, els formats addicionals i els menús s'identifiquen com a casos no gestionats.
- Les dades importades de família i impost s'associen al producte; només l'IVA d'Odoo s'assigna als impostos del producte. El recàrrec d'equivalència s'utilitza per calcular els preus de les tarifes.
- Aplicada la regla de `StockControlMode`: el valor 0 crea un consumible i els altres valors creen un producte emmagatzemable. Si Àgora no retorna aquest camp, es conserva el tipus d'un producte existent i un producte nou es crea com a consumible.
- Afegida la sincronització dels preus importats amb les llistes de preus d'Odoo vinculades. Els productes sense preu a Àgora es poden importar sense preu ni tarifa i no queden pendents per aquest motiu.
- Si cap tarifa d'Àgora té un preu fix per a un article, no es crea cap regla de preu a Odoo ni es mostra un avís de sincronització. Un preu explícit de zero crea una regla d'Odoo amb preu zero.
- Donar de baixa un producte a Àgora no provoca que s'esborri ni es modifiqui el producte d'Odoo; l'eliminació manual d'un registre importat només es permet si no està vinculat a un producte d'Odoo.
- Afegides accions massives per crear a Odoo els articles encara no vinculats i sincronitzar els articles vinculats des de la pantalla de mapatge.
- Mostrar a la fitxa dels productes d'Àgora si estan vinculats.

### Vendes i sessions de caixa

- Afegida la importació i l'actualització de tancaments de TPV d'Àgora, incloent-hi els saldos inicials, previstos i reals per forma de pagament.
- Afegida la preparació i importació de factures simplificades i abonaments simplificats com a comandes natives del TPV d'Odoo, amb referències a la factura d'origen i gestió de reintents idempotents.
- Afegida una sessió d'importació d'Odoo per cada tancament d'Àgora. Les sessions es registren amb la data de negoci d'Àgora i no generen moviments d'estoc ni apunts de diferències de caixa a partir dels saldos del tancament d'origen.
- Aplicat el recàrrec d'equivalència només si el camp `Customer.ApplySurcharge` del client de la factura està activat; el camp `SurchargeRate` de l'impost, per si sol, no indica que s'hagi aplicat el recàrrec.
- Les comandes importades es creen en esborrany i es marquen com a pagades mitjançant la validació de pagament nativa d'Odoo, després de comprovar que existeixen les seqüències de comandes del TPV.
- Importades les notes de preparació i els afegits d'Àgora com a comentaris a la línia principal de la comanda del TPV. Fins que en una versió futura s'implementin línies separades per als afegits, els seus imports i impostos s'inclouen a la línia del producte principal.
- Afegides validacions de les vinculacions de productes, IVA, recàrrec i formes de pagament. El contingut no admès de les factures continua visible amb un error i no crea una comanda parcial a Odoo.
- S'informa Àgora quan les factures s'han importat correctament. Els reintents també inclouen documents ja marcats com a processats per poder recuperar una transacció local fallida.
- La importació de factures ordinàries i abonaments encara no està inclosa i es preveu per a una versió futura.

### Validacions i proves

- Afegides validacions d'accés, empresa i coherència de les vinculacions dels catàlegs.
- Afegides proves de configuració del TPV d'Àgora i de comprovació de connexió.

### Documentació i localització

- Afegida una introducció breu del mòdul al README; el README, el full de ruta i el registre de canvis es mantenen en català.
- Establert l'anglès com a idioma original del programari i afegits els catàlegs de traducció al català i al castellà.
- Afegides les metadades i les referències de codi requerides per Odoo 16 per carregar les traduccions al català i al castellà al client web.
