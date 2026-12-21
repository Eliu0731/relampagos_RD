# Un año de relámpagos · República Dominicana

[![Abrir en Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Eliu0731/relampagos_RD/blob/main/relampagos_rd_colab.ipynb)

Video de **un fotograma por día** con cada destello que contó el **Geostationary Lightning Mapper (GLM)** del satélite
**NOAA GOES-19** sobre la República Dominicana. Los destellos se acumulan por celdas de pocos km sobre fondo oscuro,
con la paleta azul a blanco, un reloj anual con la fecha, el contador de destellos sobre tierra y, al final, la
provincia con más destellos, la que tiene más por km² y la que tiene menos.

Réplica para RD del video «A year of lightning» de **Aaron Becker** (mapped.earth), que hace lo mismo para los
48 estados contiguos de EE. UU.

## Uso

Abre el cuaderno con el botón de Colab, ejecuta las celdas **1 y 2** y luego el **panel** (celda 3). No hace falta GPU
ni ninguna cuenta.

| Opción | Qué hace |
|---|---|
| Periodo | El año que viene en el repositorio (`datos/destellos_glm_rd.npz`, 21/12/2025 – 20/12/2026) u otro periodo, que se baja de NOAA GOES-19 en AWS (desde el 7/4/2025). Un día tarda de 30 s a 1 min. |
| Formato | Vertical 1080 × 1920 (como el original), cuadrado 1080 × 1080 u horizontal 1920 × 1080. |
| Celda | 1, 2, 3 o 5 km. |
| Velocidad | 12, 18 (como el original), 24 o 30 días por segundo. Al final, el último día queda quieto 4 s con el resumen por provincia. |
| Escala de color | Logarítmica o raíz cuadrada, fija en todo el video. |
| Destellos del día | Los del día del reloj en blanco sobre el acumulado. |
| Alrededores | Mostrar también el mar y el este de Haití, más tenues. |
| Capas | Pueblos (GeoNames), picos con la altura **leída del MDT** (AWS Terrarium), cordilleras y sierras, ríos y límites provinciales. |
| Salida | MP4 (H.264), PNG del cuadro final, CSV por provincia y GIF opcional, en `salida_relampagos/`. |

## Archivos

- `glm.py`: descarga de GLM-L2-LCFA del bucket público `noaa-goes19` (un archivo cada 20 s), filtro de calidad y de la caja de RD, y lectura del archivo del repositorio.
- `mapa_relampagos.py`: cuadrícula en UTM 19N, conteo por provincia, capas fijas, fotogramas y video con ffmpeg.
- `capas_rd.py`: pueblos, picos y montañas (GeoNames, solo nombres y posiciones), alturas del MDT y ríos (igual que en `clima_pronostico`).
- `panel_relampagos.py`: el panel de Colab.
- `provincias.gpkg`: límites provinciales del IGN. `datos/haiti.gpkg`: Haití (Natural Earth 1:10m), solo de fondo. `datos/rios_principales.gpkg`: ríos derivados de SRTM.
- `fuentes/`: IBM Plex Mono (licencia OFL).

## Cómo se lee

- **Destello** (*flash*): lo que el GLM agrupa como un relámpago. El GLM ve todos los rayos, también los que no tocan tierra, de día y de noche. Su píxel mide unos 8–10 km sobre RD, así que el mapa muestra dónde se concentran los relámpagos, no el punto exacto de cada uno.
- **Día:** hora de RD (UTC−4). Solo destellos con `flash_quality_flag = 0`.
- **Contador y tabla:** destellos cuyo centro cae dentro de la capa provincial.

## Créditos

Datos: NOAA GOES-19 GLM L2 (LCFA), NOAA Open Data Dissemination en AWS. Límites: IGN-JJHM / ONE. MDT: AWS Terrarium
(SRTM). Nombres: GeoNames. Idea y estilo: Aaron Becker. Mapa: **@elisaurysuárez · inspirado en Aaron Becker**.
