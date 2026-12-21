"""Panel interactivo (ipywidgets) para Colab: un año de relámpagos sobre la República Dominicana.

    import panel_relampagos as pr
    pr.mostrar()

No hace falta ninguna cuenta ni GPU: el año 21/12/2025–20/12/2026 viene en el repositorio (datos/) y otros periodos
se bajan del bucket público de NOAA GOES-19 en AWS.
"""
import datetime as dt
import os
import sys
import traceback

AQUI_ = os.path.dirname(os.path.abspath(__file__))
if sys.path[:1] != [AQUI_]:
    sys.path.insert(0, AQUI_)
for _m in ("glm", "entln", "capas_rd", "mapa_relampagos"):
    sys.modules.pop(_m, None)

FORMATOS = [("vertical 1080 × 1920 (como el original)", "vertical"), ("cuadrado 1080 × 1080", "cuadrado"),
            ("horizontal 1920 × 1080", "horizontal")]
CELDAS = [("1 km (más detalle, más granulado)", 1.0), ("2 km", 2.0), ("3 km", 3.0), ("5 km (como el original)", 5.0)]
VELOCIDAD = [("12 días por segundo (~31 s)", 12), ("18 días por segundo (~21 s, como el original)", 18),
             ("24 días por segundo (~16 s)", 24), ("30 días por segundo (~13 s)", 30)]
ESCALAS = [("logarítmica (se ven también las zonas con pocos)", "log"), ("raíz cuadrada (resalta los máximos)", "raiz")]
PUEBLOS = [("ninguno", 0), ("6 más poblados (GeoNames)", 6), ("10 más poblados", 10), ("15 más poblados", 15)]
PICOS = [("ninguno", 0), ("3 más altos", 3), ("5 más altos", 5), ("8 más altos", 8)]
MONTANAS = [("ninguna", 0), ("3 cordilleras o sierras", 3), ("5 cordilleras o sierras", 5)]
RIOS = [("sin ríos", None), ("solo los grandes (cuenca ≥ 1 000 km²)", 1000), ("principales (cuenca ≥ 300 km²)", 300)]


def mostrar(salida="salida_relampagos", trabajo="trabajo_relampagos"):
    import ipywidgets as W
    from IPython.display import Image as IPImage, Video, clear_output, display
    import entln
    import glm
    import mapa_relampagos as mr

    est = {"description_width": "140px"}
    ancho = lambda: W.Layout(width="520px")  # noqa: E731

    def titulo(t):
        return W.HTML(f"<b style='font:13px sans-serif'>{t}</b>")

    rep = glm.periodo_repo()
    txt_rep = (f"el año del repositorio ({rep[0]:%d/%m/%Y} – {rep[1]:%d/%m/%Y})" if rep else "(no hay datos en el repo)")
    tb_per = W.RadioButtons(options=[(f"GOES-19 GLM: {txt_rep}", "repo"),
                                     ("GOES-19 GLM: otro periodo (se baja de NOAA)", "otro"),
                                     ("ENTLN / AEM: tu propio archivo (CSV, JSON, UALF o ZIP)", "entln")],
                            value="repo" if rep else "otro", description="Datos", style=est,
                            layout=W.Layout(width="680px"))
    ayer = dt.date.today() - dt.timedelta(days=1)
    dp_ini = W.DatePicker(value=ayer - dt.timedelta(days=29), description="Desde", style=est, disabled=True)
    dp_fin = W.DatePicker(value=ayer, description="Hasta", style=est, disabled=True)
    nota_per = W.HTML("<span style='font:12px sans-serif;color:#555;margin-left:144px'>Bajar un día tarda de 30 s a "
                      "1 min (son ~4 300 archivos del satélite). Un mes, unos 20–30 min; un año, varias horas. "
                      "Lo bajado queda en caché en esta sesión.</span>")

    # ENTLN / AEM (Earth Networks): no hay acceso público; se sube el archivo comprado o pedido a AEM
    up_en = W.FileUpload(accept=".csv,.txt,.json,.ualf,.zip", multiple=True, description="Subir archivo(s)",
                         layout=W.Layout(width="200px"))
    tx_en = W.Text(value="", placeholder="/content/drive/MyDrive/entln/*.csv (opcional, en vez de subir)",
                   description="o ruta en Drive", layout=W.Layout(width="620px"), style=est)
    dd_en_tipo = W.Dropdown(options=[("todos (nube-tierra e intranube)", "todos"), ("solo nube-tierra (CG)", "nube-tierra"),
                                     ("solo intranube (IC)", "intranube")], value="todos", description="Tipo",
                            layout=ancho(), style=est)
    dd_en_tz = W.Dropdown(options=[("UTC (como entrega AEM)", "UTC"), ("hora de RD", "America/Santo_Domingo")],
                          value="UTC", description="Hora del archivo", layout=ancho(), style=est)
    cb_en_fechas = W.Checkbox(value=False, description="Usar las fechas Desde/Hasta (si no, todo el archivo)",
                              indent=False, layout=W.Layout(width="520px", margin="0 0 0 144px"))
    nota_en = W.HTML("<span style='font:12px sans-serif;color:#555;margin-left:144px;display:inline-block;width:560px'>"
                     "ENTLN no tiene acceso público: AEM lo vende (Sferic Maps Lightning Archive exporta CSV; el Lightning "
                     "Data Feed da CSV, JSON o UALF). El archivo necesita hora, latitud y longitud; si trae el tipo "
                     "(0/CG nube-tierra, 1/IC intranube) se puede filtrar.</span>")
    caja_en = W.VBox([W.HBox([W.HTML("", layout=W.Layout(width="144px")), up_en]), tx_en, dd_en_tipo, dd_en_tz,
                      cb_en_fechas, nota_en])

    def cambia_per(_=None):
        dp_ini.disabled = dp_fin.disabled = tb_per.value == "repo"
        caja_en.layout.display = "" if tb_per.value == "entln" else "none"
        nota_per.layout.display = "" if tb_per.value == "otro" else "none"
    tb_per.observe(cambia_per, "value")
    cambia_per()

    dd_fmt = W.Dropdown(options=FORMATOS, value="vertical", description="Formato", layout=ancho(), style=est)
    dd_cel = W.Dropdown(options=CELDAS, value=2.0, description="Celda", layout=ancho(), style=est)
    dd_vel = W.Dropdown(options=VELOCIDAD, value=18, description="Velocidad", layout=ancho(), style=est)
    dd_esc = W.Dropdown(options=ESCALAS, value="log", description="Escala de color", layout=ancho(), style=est)
    cb_dia = W.Checkbox(value=True, description="Destellos del día en blanco sobre el acumulado", indent=False,
                        layout=W.Layout(width="520px", margin="0 0 0 144px"))
    cb_alr = W.Checkbox(value=False, description="Mostrar también el mar y el este de Haití (más tenue)", indent=False,
                        layout=W.Layout(width="520px", margin="0 0 0 144px"))
    dd_pue = W.Dropdown(options=PUEBLOS, value=0, description="Pueblos", layout=ancho(), style=est)
    dd_pic = W.Dropdown(options=PICOS, value=0, description="Picos", layout=ancho(), style=est)
    dd_mon = W.Dropdown(options=MONTANAS, value=0, description="Montañas", layout=ancho(), style=est)
    dd_rio = W.Dropdown(options=RIOS, value=None, description="Ríos", layout=ancho(), style=est)
    cb_prov = W.Checkbox(value=True, description="Límites provinciales", indent=False,
                         layout=W.Layout(width="520px", margin="0 0 0 144px"))
    tx_t1 = W.Text(value="UN AÑO DE", description="Título (línea 1)", layout=ancho(), style=est)
    tx_t2 = W.Text(value="RELÁMPAGOS", description="Título (línea 2)", layout=ancho(), style=est)
    tx_sub = W.Textarea(value="cada destello sobre República\nDominicana, un fotograma por día",
                        description="Subtítulo", layout=W.Layout(width="520px", height="52px"), style=est)
    cb_gif = W.Checkbox(value=False, description="Hacer también un GIF (540 px de ancho)", indent=False,
                        layout=W.Layout(width="520px", margin="0 0 0 144px"))
    cb_bajar = W.Checkbox(value=True, description="Descargar el MP4 al terminar", indent=False,
                          layout=W.Layout(width="520px", margin="0 0 0 144px"))
    dp_prev = W.DatePicker(value=None, description="Vista previa al", style=est)
    bt_prev = W.Button(description="Vista previa", icon="eye", layout=W.Layout(width="150px"))
    bt_gen = W.Button(description="Generar video", button_style="primary", icon="play", layout=W.Layout(width="190px"))
    barra = W.FloatProgress(value=0, min=0, max=1, description="", layout=W.Layout(width="520px"))
    estado = W.HTML("<span style='font:12px sans-serif;color:#555'>Listo para generar.</span>")
    salida_w = W.Output()

    def poner(f, t):
        barra.value = max(0.0, min(1.0, f))
        estado.value = f"<span style='font:12px sans-serif;color:#333'>{int(barra.value * 100)} % · {t}</span>"

    cache = {}

    def datos():
        if tb_per.value == "entln":
            return datos_entln()
        clave = ("repo",) if tb_per.value == "repo" else ("otro", dp_ini.value, dp_fin.value)
        if clave not in cache:
            if tb_per.value == "repo":
                poner(0.01, "leyendo los destellos del repositorio")
                cache[clave] = glm.cargar()
            else:
                if not dp_ini.value or not dp_fin.value:
                    raise ValueError("Elige las dos fechas del periodo.")
                cache[clave] = glm.descargar(dp_ini.value, dp_fin.value, trabajo,
                                             progreso=lambda f, t: poner(f * 0.5, t))
        return cache[clave]

    def datos_entln():
        import glob as _glob
        archivos = []
        v = up_en.value
        items = v.values() if isinstance(v, dict) else v     # ipywidgets 7 (dict) u 8 (tupla)
        for it in items:
            nombre = it.get("name") or it.get("metadata", {}).get("name", "archivo.csv")
            archivos.append((nombre, bytes(it["content"])))
        if tx_en.value.strip():
            rutas = sorted(_glob.glob(os.path.expanduser(tx_en.value.strip())))
            if not rutas:
                raise ValueError(f"No encuentro archivos en {tx_en.value.strip()}")
            archivos += rutas
        if not archivos:
            raise ValueError("Sube el archivo de ENTLN o escribe su ruta en Drive.")
        poner(0.02, f"leyendo {len(archivos)} archivo(s) de ENTLN")
        ini, fin = (dp_ini.value, dp_fin.value) if cb_en_fechas.value else (None, None)
        d = entln.cargar(archivos, dd_en_tipo.value, dd_en_tz.value, ini, fin)
        print(f"ENTLN: {mr.miles(len(d['lat']))} relámpagos en la caja de RD, del {d['d0']:%d/%m/%Y} al {d['d1']:%d/%m/%Y}")
        return d

    def opciones():
        return dict(formato=dd_fmt.value, celda_km=dd_cel.value, alrededores=cb_alr.value,
                    capas={"pueblos": dd_pue.value, "picos": dd_pic.value, "montanas": dd_mon.value,
                           "rios": dd_rio.value, "provincias": cb_prov.value},
                    titulo=(tx_t1.value.strip() + ("\n" + tx_t2.value.strip() if tx_t2.value.strip() else "")) or None,
                    subtitulo=tx_sub.value.strip() or None)

    def avisar_huecos(d):
        malos = [k for k, (n, ok) in d["cobertura"].items() if n < 3600 or ok < 0.9 * max(n, 1)]
        if malos:
            print(f"Aviso: {len(malos)} días con datos del satélite incompletos (menos del 90 % de los archivos): "
                  + ", ".join(malos[:12]) + (" …" if len(malos) > 12 else ""))

    def vista(_):
        bt_prev.disabled = bt_gen.disabled = True
        with salida_w:
            clear_output()
            try:
                d = datos()
                o = opciones()
                P = mr.preparar(d, o["formato"], o["celda_km"], o["alrededores"], o["capas"], trabajo, o["titulo"],
                                o["subtitulo"], progreso=lambda f, t: poner(0.5 + f * 0.4, t))
                k = d["n_dias"] - 1
                if dp_prev.value:
                    k = min(max((dp_prev.value - d["d0"]).days, 0), d["n_dias"] - 1)
                poner(0.95, "dibujando el fotograma")
                im = mr.cuadro(P, k, cb_dia.value, dd_esc.value, resumen=1.0 if k == d["n_dias"] - 1 else 0.0)
                os.makedirs(salida, exist_ok=True)
                ruta = os.path.join(salida, "vista_previa.png")
                im.save(ruta)
                poner(1.0, "vista previa lista")
                display(IPImage(filename=ruta, width=420 if o["formato"] == "vertical" else 720))
            except Exception as e:  # noqa: BLE001
                estado.value = f"<span style='font:12px sans-serif;color:#b00'>Error: {e}</span>"
                traceback.print_exc()
        bt_prev.disabled = bt_gen.disabled = False

    def generar(_):
        bt_prev.disabled = bt_gen.disabled = True
        with salida_w:
            clear_output()
            try:
                d = datos()
                avisar_huecos(d)
                o = opciones()
                base = 0.5 if tb_per.value == "otro" else 0.05
                r = mr.generar(d, fps=dd_vel.value, destellos_dia=cb_dia.value, escala=dd_esc.value, gif=cb_gif.value,
                               salida=salida, trabajo=trabajo,
                               progreso=lambda f, t: poner(base + f * (1 - base), t), **o)
                t = r["P"]["tabla"]
                print(f"Destellos sobre tierra en RD: {mr.miles(r['P']['total_rd'])}")
                print(t.head(10).to_string(index=False))
                print("\nArchivos:", r["mp4"], r["png"], r["csv"], r.get("gif", ""), sep="\n  ")
                display(IPImage(filename=r["png"], width=420 if o["formato"] == "vertical" else 720))
                display(Video(r["mp4"], embed=False, width=420 if o["formato"] == "vertical" else 720))
                if cb_bajar.value:
                    try:
                        from google.colab import files
                        files.download(r["mp4"])
                    except Exception:  # noqa: BLE001
                        pass
            except Exception as e:  # noqa: BLE001
                estado.value = f"<span style='font:12px sans-serif;color:#b00'>Error: {e}</span>"
                traceback.print_exc()
        bt_prev.disabled = bt_gen.disabled = False

    bt_prev.on_click(vista)
    bt_gen.on_click(generar)
    display(W.VBox([
        titulo("Datos"), tb_per, W.HBox([dp_ini, dp_fin]), nota_per, caja_en,
        titulo("Video"), dd_fmt, dd_cel, dd_vel, dd_esc, cb_dia, cb_alr,
        titulo("Capas"), dd_pue, dd_pic, dd_mon, dd_rio, cb_prov,
        titulo("Textos"), tx_t1, tx_t2, tx_sub,
        titulo("Salida"), cb_gif, cb_bajar,
        W.HBox([dp_prev, bt_prev]), W.HBox([bt_gen]), barra, estado, salida_w]))
