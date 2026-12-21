# Un año de relámpagos · República Dominicana

[![Abrir en Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Eliu0731/relampagos_RD/blob/main/relampagos_rd_colab.ipynb)

Video de **un fotograma por día** con cada destello que contó el **Geostationary Lightning Mapper (GLM)** del satélite
**NOAA GOES-19** sobre la República Dominicana. Los destellos se acumulan por celdas de pocos km sobre fondo oscuro,
con la paleta azul a blanco, un reloj anual con la fecha, el contador de destellos sobre tierra y, al final, la
provincia con más destellos, la que tiene más por km² y la que tiene menos.

Réplica para RD del video «A year of lightning» de **Aaron Becker** (mapped.earth), que hace lo mismo para los
48 estados contiguos de EE. UU.

<img src="ejemplos/relampagos_rd_vertical.gif" width="320" alt="Un año de relámpagos sobre RD, un fotograma por día">

Del 21/12/2025 al 20/12/2026 el GLM contó **841 418 destellos sobre tierra en RD**. San Juan tuvo más (106 231),
Elías Piña tuvo más por km² (51) y Peravia menos (3,5 por km²). Tabla completa en `ejemplos/`.

## Uso

Abre el cuaderno con el botón de Colab, ejecuta las celdas **1 y 2** y luego el **panel** (celda 3). No hace falta GPU
ni ninguna cuenta.

| Opción | Qué hace |
|---|---|
| Datos | **GOES-19 GLM** con el año que viene en el repositorio (`datos/destellos_glm_rd.npz`, 21/12/2025 – 20/12/2026) u otro periodo, que se baja de NOAA GOES-19 en AWS (desde el 7/4/2025; un día tarda de 30 s a 1 min), o **ENTLN / AEM** con tu propio archivo (ver abajo). |
| Formato | Vertical 1080 × 1920 (como el original), cuadrado 1080 × 1080 u horizontal 1920 × 1080. |
| Celda | 1, 2, 3 o 5 km. |
| Velocidad | 12, 18 (como el original), 24 o 30 días por segundo. Al final, el último día queda quieto 4 s con el resumen por provincia. |
| Escala de color | Logarítmica o raíz cuadrada, fija en todo el video. |
| Destellos del día | Los del día del reloj en blanco sobre el acumulado. |
| Alrededores | Mostrar también el mar y el este de Haití, más tenues. |
| Capas | Pueblos (GeoNames), picos con la altura **leída del MDT** (AWS Terrarium), cordilleras y sierras, ríos y límites provinciales. |
| Salida | MP4 (H.264), PNG del cuadro final, CSV por provincia y GIF opcional, en `salida_relampagos/`. |

## Datos ENTLN / AEM

La red **Earth Networks Total Lightning Network (ENTLN)**, hoy de **AEM**, no tiene acceso público: se compra o se pide
a AEM (Sferic Maps Lightning Archive exporta CSV o KML; el Lightning Data Feed entrega CSV, JSON o UALF; la Lightning
API pide clave). En el panel, elige **ENTLN / AEM**, sube el archivo (o escribe su ruta en Drive) y listo:

- Sirven CSV o TXT con encabezado, JSON, UALF o un ZIP con varios. Hace falta **hora, latitud y longitud**; los nombres de columna se reconocen solos (`timestamp`, `latitude`, `longitude`, …).
- Si el archivo trae el **tipo** (0 o CG = nube-tierra, 1 o IC = intranube) puedes quedarte con uno de los dos.
- La hora se toma en **UTC** (como la entrega AEM) o en hora de RD, según elijas.
- ENTLN ubica cada relámpago con precisión de cientos de metros, así que no se reparte en el píxel como el GLM.

## Archivos

- `datos/destellos_glm_rd.npz`: 1,56 millones de destellos del GLM en la caja de RD (21/12/2025–20/12/2026).
- `entln.py`: lectura de archivos ENTLN/AEM.
- `glm.py`: descarga de GLM-L2-LCFA del bucket público `noaa-goes19` (un archivo cada 20 s), filtro de calidad y de la caja de RD, y lectura del archivo del repositorio.
- `mapa_relampagos.py`: cuadrícula en UTM 19N, conteo por provincia, capas fijas, fotogramas y video con ffmpeg.
- `capas_rd.py`: pueblos, picos y montañas (GeoNames, solo nombres y posiciones), alturas del MDT y ríos (igual que en `clima_pronostico`).
- `panel_relampagos.py`: el panel de Colab.
- `provincias.gpkg`: límites provinciales del IGN. `datos/haiti.gpkg`: Haití (Natural Earth 1:10m), solo de fondo. `datos/rios_principales.gpkg`: ríos derivados de SRTM.
- `fuentes/`: IBM Plex Mono (licencia OFL).

## Cómo se lee

- **Destello** (*flash*): lo que el GLM agrupa como un relámpago. El GLM ve todos los rayos, también los que no tocan tierra, de día y de noche. Su píxel mide unos 8–10 km sobre RD, así que el mapa muestra dónde se concentran los relámpagos, no el punto exacto de cada uno.
- **Malla del GLM:** el GLM ubica los destellos cerca del centro de sus píxeles (malla de ~0,08°). Para que el mapa no salga en cuadritos, al dibujar cada destello se reparte al azar dentro de su píxel (semilla fija) y se suaviza ~2 km; el conteo por provincia usa la posición original.
- **Día:** hora de RD (UTC−4). Solo destellos con `flash_quality_flag = 0`.
- **Huecos:** NOAA no tiene datos completos del GLM del 15 al 17 de julio de 2026 (el 16 casi nada), así que esos días suman poco.
- **Contador y tabla:** destellos cuyo centro cae dentro de la capa provincial.

## Créditos

Datos: NOAA GOES-19 GLM L2 (LCFA), NOAA Open Data Dissemination en AWS; o ENTLN de AEM con archivo propio. Límites: IGN-JJHM / ONE. MDT: AWS Terrarium
(SRTM). Nombres: GeoNames. Idea y estilo: Aaron Becker. Mapa: **@elisaurysuárez · inspirado en Aaron Becker**.
