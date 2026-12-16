# Fixtures FS8

Los dos JSONL de `raw/` contienen **24 registros sintéticos de un caso
ficticio**. Se regeneran con semilla 808:

```bash
python scripts/generate_fs8_raw.py --out data/fs8/raw
```

No son un dataset copiado. Combinan de forma didáctica la procedencia ya
presente en Criba: los PDF, manifiesto y oro de FS1/FS5; las extracciones y el
feedback sembrados en FS2; y una respuesta grabada de FS10. Los nombres,
teléfonos, correos `example.com`, Meridian Logistics y Northstar Health son
ficticios.

El contrato es 24 bronce → 18 plata + 4 cuarentena + 2 duplicados retirados.
`fs8-19` y `fs8-20` tienen correo inválido; `fs8-21` no tiene perfil corregido;
`fs8-22` tiene una fecha inválida. `fs8-dup-a` y `fs8-dup-b` son revisiones
posteriores de `fs8-01` y `fs8-11`, respectivamente. Los otros 18 registros
son válidos. Cada registro conserva `source_kind`, `source_ref` y
`source_version` para explicar su linaje.
