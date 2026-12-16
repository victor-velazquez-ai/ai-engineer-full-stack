# Documento de diseño · nombre del sistema

<!--
Copia este archivo y llena cada sección. No cambies los títulos de nivel dos:
el verificador los busca en este orden. Borra estos comentarios al terminar.
Toda cifra del documento vive en la tabla de Números, con su unidad y su
procedencia. Procedencia es "ejemplo docente" o una URL https con su fecha de
consulta en formato AAAA-MM-DD.
-->

## Requisitos

### Funcionales

<!-- Lo que el sistema hace. Una viñeta por capacidad. -->

### No funcionales

<!-- Qué cualidad debe alcanzar: latencia por percentil, costo, durabilidad. -->

### Restricciones

<!-- Límites que no podemos mover: aislamiento, modelos, datos, presupuesto. -->

## Supuestos

<!-- Datos provisionales escritos: volumen, tokens, mezcla de tráfico. -->

## Números

<!-- Una fila por cifra. Las cifras del resto del documento deben estar aquí. -->

| concepto | valor | unidad | procedencia |
|---|---|---|---|

## Presupuesto por petición

<!--
Reparte la latencia y el costo de una petición entre sus pasos. Usa ms o s y
US$. Escribe un guion largo si un paso no tiene latencia o costo propio. La
última fila se llama total.
-->

| paso | latencia | costo | procedencia |
|---|---|---|---|

## Arquitectura pieza por pieza

<!-- Cada pieza: qué hace, por qué existe y qué se rompe si la quitas. -->

## Plan de falla

<!--
Una fila por falla. Al menos una es del modelo o del proveedor: demasiadas
peticiones, proveedor caído o respuesta inválida.
-->

| falla | señal | respuesta | qué ve el usuario |
|---|---|---|---|

## Compensaciones

<!-- Una viñeta por compensación, con este formato:
- **Nombre de la decisión.** **Ganamos:** qué mejora. **Pagamos:** qué cuesta.
-->

## Métricas

<!-- Cómo sabes que funciona: objetivo interno, percentiles, errores, calidad, costo y seguridad. -->

## Defensa en cinco minutos

<!-- Un minuto por bloque: requisitos, números, camino normal, fallas, compensaciones. -->

## Preguntas abiertas

<!-- Lo que todavía no sabes y cómo lo vas a averiguar. -->

## Pedírselo a un agente

Si un agente redacta el diseño, pídele estos seis puntos y revísalos uno por uno:

- requisitos y números escritos antes del diagrama;
- presupuesto por petición, de latencia y de costo;
- plan de falla del proveedor del modelo;
- límites de tasa del proveedor y qué hace el sistema al tocarlos;
- costo mensual estimado, con volumen, precio y fecha;
- métricas de éxito.

Revisa también la procedencia de cada cifra, el aislamiento entre clientes y
las dos compensaciones. Después corre el verificador.
