# Evidencia de auditoría Fase 2

SHA fuente: `e5d468a`. Registros saneados; rutas locales usan marcadores y
los IDs del sondeo usan `<AD_ID>`. No se incluyen logs crudos del fallo SQL
ni el archivo privado de patrones. `privacy.json` conserva conteos de grep
y la comprobación de reconstrucción del hash sin su valor.

`mcp-probe.py.txt` es el sondeo usado, con la comprobación de hash adaptada
al ajuste de líneas del formateador. Requiere un stack de auditoría vacío
y los puertos especificados; crea datos y una base sin migrar intencionalmente.
Sus procesos HTTP/proxy se cierran al terminar. No es un test de la suite.

`function-matrix.json` conserva referencias por contexto de pytest y revisión
manual de subprocess. La cobertura source=tianguis no instrumenta fixtures
de tests: esos renglones fueron revisados manualmente.

`manifest.json` contiene SHA-256 de los artefactos saneados previos a este
README; no son hashes de autenticación ni de capturas crudas.
