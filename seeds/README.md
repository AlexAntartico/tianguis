# Seeds

Datos iniciales de tianguis, según `docs/ARCHITECTURE.md` §8.

## `taxonomy.yaml`

Taxonomía inicial: **10 categorías** con **4–6 subcategorías** cada una
(**52 claves** en total, contando raíces y subcategorías). La primera categoría
es `CMP` (Cómputo), siguiendo `docs/ARCHITECTURE.md` §5.

Cada nodo declara `name`, `description`, `synonyms` y `excludes`; cada
subcategoría añade `attr_schema`, un JSON Schema estricto
(`type: object`, `additionalProperties: false`) con los atributos que un agente
puede enviar en `post_ad`. Las categorías raíz no llevan `attr_schema`: el nivel
contra el que se publica es la subcategoría.

- Alfabeto de claves: `A–Z` y `2–9`, sin `O`, `I`, `0` ni `1`; 3 caracteres por
  nivel; formato `CAT:SUB` (por ejemplo `CMP:LAP`).
- El archivo se valida con `tianguis.domain.taxonomy.load_taxonomy` (claves,
  estructura, JSON Schemas, duplicados y jerarquía) antes de tocar la base de
  datos.
- Los campos `price`, `currency` y `location` no son atributos: son columnas de
  `ads` (ver §5).

## Carga idempotente

```bash
make up        # Postgres 16 + pgvector
make migrate   # alembic upgrade head
make seed      # python -m tianguis.db.seed
```

El seed hace *upsert* por código en `categories`; correrlo dos veces deja el
mismo contenido y la segunda corrida reporta
`taxonomy seed: inserted=0 updated=0 unchanged=52`.

En pruebas, la carga idempotente se verifica en
`tests/integration/test_taxonomy_seed.py` (dos corridas y CLI real sobre una base
temporal) y su snapshot dorado en `tests/regression/test_snapshot_seed.py`.
