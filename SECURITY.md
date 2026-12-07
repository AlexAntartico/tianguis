# Política de seguridad

## Reportar una vulnerabilidad
- Usa el **reporte privado de vulnerabilidades de GitHub** (pestaña **Security → Report a vulnerability** en https://github.com/AlexAntartico/tianguis/security/advisories/new), o
- escribe a **security@tianguis.si**.
No publiques detalles hasta que haya un arreglo. Respuesta inicial objetivo: 7 días (objetivo, no garantía).

## Versiones soportadas
Solo la última versión publicada en PyPI.

## Alcance
Dentro: servidor MCP (`mcp.tianguis.si`), paquete `tianguis` en PyPI, CI/publicación.
Incluye explícitamente:
- **Prompt injection**: anuncios, descripciones o metadatos que logren que el servidor o un agente cliente ejecute acciones no autorizadas, filtre datos de otros usuarios o eluda límites/permisos de las herramientas MCP.
- Escalada entre tenants/agentes, abuso de búsqueda vectorial para exfiltrar datos, bypass de rate limit, inyección SQL.
Fuera: que un LLM externo "diga" algo sin impacto de seguridad; DoS volumétrico; ingeniería social.
