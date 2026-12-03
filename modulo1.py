import time
import io
import gc
import fitz
import pandas as pd
import streamlit as st
from PIL import Image
from datetime import datetime
from google import genai
from google.genai import types

def extraer_fuentes(resp):
    fuentes = []
    try:
        meta = resp.candidates[0].grounding_metadata
        for chunk in getattr(meta, "grounding_chunks", []) or []:
            web = getattr(chunk, "web", None)
            if web:
                fuentes.append(getattr(web, "title", "Consulta DOF / SNICE"))
    except Exception:
        pass
    return list(dict.fromkeys(fuentes))

def llamar_ia(contenido):
    api_key = str(st.secrets["GEMINI_API_KEY"]).strip().strip('"').strip("'")
    clave_busqueda = "google_" + "search"
    herramienta = [types.Tool(**{clave_busqueda: {}})]
    cfg = types.GenerateContentConfig(tools=herramienta, temperature=0.1)
    for version in ["v1beta", "v1"]:
        try:
            client = genai.Client(api_key=api_key, http_options={"api_version": version})
            modelos = [m.name for m in client.models.list() if "gemini" in m.name and "embedding" not in m.name and "imagen" not in m.name]
            preferidos = [m for m in modelos if "flash" in m] + modelos
            for mod in preferidos:
                try:
                    return client.models.generate_content(model=mod, contents=contenido, config=cfg)
                except Exception:
                    continue
        except Exception:
            continue
    raise RuntimeError("No se encontró un modelo activo en tu API Key.")

def preparar_archivo_para_ia(archivo):
    nombre = archivo.name.lower()
    if nombre.endswith((".xlsx", ".xls")):
        hojas = pd.read_excel(io.BytesIO(archivo.getvalue()), sheet_name=None)
        texto_excel = []
        for nombre_hoja, df in hojas.items():
            df_limpio = df.dropna(how="all").dropna(axis=1, how="all")
            texto_excel.append(f"--- HOJA DE EXCEL: {nombre_hoja} ---\n{df_limpio.to_csv(index=False)}")
        return "\n\n".join(texto_excel)
    return types.Part.from_bytes(data=archivo.getvalue(), mime_type=archivo.type)

def generar_folio_siguiente(supabase):
    anio = datetime.now().year
    prefijo = f"IMP-{anio}-"
    res = supabase.table("importaciones").select("referencia").like("referencia", f"{prefijo}%").execute()
    max_num = 0
    for r in (res.data or []):
        try:
            num = int(r["referencia"].replace(prefijo, ""))
            if num > max_num:
                max_num = num
        except ValueError:
            continue
    return f"{prefijo}{max_num + 1:03d}"

def mostrar_modulo1(supabase, user):
    st.title("📦 Módulo 1: Pedido, Clasificación IA y Pre-Costeo")
    provs_db = supabase.table("proveedores").select("id, razon_social, moneda_pago").execute()
    if not provs_db.data:
        st.warning("⚠️ Primero da de alta un proveedor en el 'Catálogo de Proveedores'.")
        return

    tab_nueva, tab_gestion = st.tabs(["➕ 1. Analizar Sales Confirmation", "🔍 2. Revisar Etiqueta e Impuestos"])

    with tab_nueva:
        prov_map = {f"{p['razon_social']} ({p['moneda_pago']})": p for p in provs_db.data}
        folio_auto = generar_folio_siguiente(supabase)
        c1, c2, c3, c4 = st.columns(4)
        c1.text_input("Folio Pedido (Automático)", value=folio_auto, disabled=True)
        prov_sel = c2.selectbox("Proveedor *", list(prov_map.keys()))
        regimen_sel = c3.selectbox("Régimen", ["DEFINITIVA", "TEMPORAL"])
        incoterm_sel = c4.selectbox("Incoterm", ["EXW", "FOB", "FCA", "CIF", "CPT", "DAP", "DDP"])
        desc_manual = st.text_area("Descripción técnica, material o uso del producto (opcional):")
        archivo_sc = st.file_uploader("📄 Sube Sales Confirmation (Excel, PDF o Imagen) *", type=["xlsx", "xls", "pdf", "png", "jpg", "jpeg"])

        if st.button("🤖 Analizar Sales Confirmation y Guardar", type="primary", use_container_width=True):
            if not archivo_sc:
                st.error("⚠️ Sube la Sales Confirmation antes de continuar.")
            else:
                with st.spinner("🌐 Consultando DOF / SNICE en tiempo real y analizando partidas..."):
                    try:
                        folio_final = generar_folio_siguiente(supabase)
                        contenido_doc = preparar_archivo_para_ia(archivo_sc)
                        prompt_sc = f"""Eres especialista senior en Clasificación Arancelaria y Normas Oficiales Mexicanas (NOMs) para aduanas en México.
USA OBLIGATORIAMENTE TU HERRAMIENTA DE CONSULTA EN INTERNET EN TIEMPO REAL para verificar las tasas vigentes del IGI (incluyendo decretos y reformas recientes publicadas en el Diario Oficial de la Federación DOF y SNICE, como incrementos arancelarios vigentes de 25% a 35% o 50% en sectores sensibles como juguetes, artículos festivos, textiles, calzado, acero, etc.) y las NOMs vigentes.

Analiza esta Sales Confirmation (Contexto adicional: {desc_manual or 'Ninguno'}).
IMPORTANTE DE FORMATO: NO incluyas corchetes ni números de referencia como [1.5] dentro del texto ni dentro de las celdas de las tablas; deja las referencias únicamente al final.

Estructura tu dictamen obligatoriamente en estas 4 secciones claras:

### 1. 📋 Desglose Detallado por Partida / Producto
Tabla en Markdown con TODAS las partidas: No., SKU, Descripción y Material, Cantidad y Unidad, Precio Unitario, Valor Total, Fracción TIGIE (8 dígitos) + NICO (10 dígitos), % IGI VIGENTE (verificado en DOF/SNICE), NOM de Etiquetado y RRNA/Permisos.

### 2. 📦 Agrupación por Fracción Arancelaria (Para Pedimento)
Agrupa los productos que comparten la misma fracción TIGIE indicando: Fracción + NICO, descripción legal, partidas incluidas, suma total de unidades/peso, valor total agrupado, % IGI vigente y RRNA.

### 3. 🏷️ Agrupación por Norma Oficial Mexicana (NOM) de Etiquetado
Agrupa los productos cubiertos por la misma NOM indicando: NOM aplicable, partidas incluidas y checklist exacto de datos obligatorios en español.

### 4. ⚠️ Observaciones Críticas y Sustento Legal Vigente
Cita el decreto o reforma del DOF/SNICE que respalda el % IGI asignado y señala cualquier alerta aduanal."""

                        resp = llamar_ia([contenido_doc, prompt_sc])
                        fuentes = extraer_fuentes(resp)
                        texto_final = resp.text
                        if fuentes:
                            texto_final += "\n\n---\n**🌐 Fuentes oficiales consultadas en tiempo real:**\n" + "\n".join(f"- {f}" for f in fuentes)

                        prov_obj = prov_map[prov_sel]
                        supabase.table("importaciones").insert({
                            "referencia": folio_final, "proveedor_id": prov_obj["id"], "regimen": regimen_sel,
                            "incoterm": incoterm_sel, "moneda": prov_obj["moneda_pago"],
                            "productos_descripcion": desc_manual, "analisis_clasificacion_ia": texto_final,
                            "etiqueta_aprobada": False, "estatus_modulo1": "EN REVISIÓN DE ETIQUETA",
                            "creado_por": user["usuario"]
                        }).execute()
                        st.success(f"✅ Pedido **{folio_final}** analizado con leyes vigentes y guardado.")
                        st.markdown(texto_final)
                    except Exception as e:
                        st.error(f"❌ Error al procesar el archivo: {e}")

    with tab_gestion:
        ords_db = supabase.table("importaciones").select("*").order("id", desc=True).execute()
        if not ords_db.data:
            st.info("No hay pedidos registrados aún.")
            return

        ord_map = {f"{o['referencia']} — [{o['estatus_modulo1']}]": o for o in ords_db.data}
        op = ord_map[st.selectbox("Selecciona operación:", list(ord_map.keys()))]
        with st.expander("📄 Ver Dictamen por Partida, Fracción y NOMs"):
            st.markdown(op.get("analisis_clasificacion_ia") or "")

        st.subheader("🏷️ Paso A: Validación de Previo de Etiqueta")
        archivos_etiq = st.file_uploader("Sube los previos de etiqueta de todos los productos (Imágenes o PDFs, sin límite de cantidad)", type=["png", "jpg", "jpeg", "pdf"], accept_multiple_files=True, key="etiq_up")
        if st.button("🤖 Revisar Todas las Etiquetas con IA", use_container_width=True) and archivos_etiq:
            barra = st.progress(0, text="Iniciando auditoría visual de etiquetas...")
            filas_tabla = []
            for idx, f in enumerate(archivos_etiq):
                barra.progress((idx + 1) / len(archivos_etiq), text=f"🌐 Auditando ({idx + 1}/{len(archivos_etiq)}): {f.name}...")
                try:
                    partes_archivo = []
                    if f.name.lower().endswith(".pdf"):
                        doc_pdf = fitz.open(stream=f.read(), filetype="pdf")
                        for num_pag in range(min(len(doc_pdf), 4)):
                            pix = doc_pdf[num_pag].get_pixmap(dpi=150)
                            partes_archivo.append(types.Part.from_bytes(data=pix.tobytes("jpeg", jpg_quality=80), mime_type="image/jpeg"))
                        doc_pdf.close()
                    else:
                        img = Image.open(f).convert("RGB")
                        img.thumbnail((1500, 1500))
                        buf = io.BytesIO()
                        img.save(buf, format="JPEG", quality=80)
                        partes_archivo.append(types.Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg"))

                    prompt_e = f"""Eres auditor experto en Normas Oficiales Mexicanas (NOMs) de etiquetado comercial y sanitario para aduana en México (NOM-141-SSA1/SCFI, NOM-050-SCFI, NOM-024-SCFI, NOM-004-SE, etc.).
Dictamen previo de clasificación y NOMs aplicables a esta operación:
{op.get('analisis_clasificacion_ia')}

Audita ÚNICAMENTE este arte de etiqueta ({f.name}).
REGLAS ESTRICTAS DE RESPUESTA:
- NO escribas párrafos largos ni corchetes de citas como [1.2].
- Devuelve ÚNICAMENTE UNA SOLA FILA DE TABLA MARKDOWN (sin encabezados repetidos, solo la fila empezando y terminando con |) con exactamente estas 10 columnas:

| {f.name} | SKU y Producto | NOM Aplicable | ✅ o ❌ Denominación | ✅ o ❌ Contenido Neto | ✅ o ❌ País Origen | ✅ o ❌ Importador/RFC | ✅ o ❌ Ingredientes/Instructivo/Garantía | ✅ CUMPLE o ❌ CORREGIR | Qué corregir exactamente (o "Sin observaciones") |"""

                    resp_e = None
                    for intento in range(3):
                        try:
                            resp_e = llamar_ia(partes_archivo + [prompt_e])
                            break
                        except Exception:
                            time.sleep(3)
                    if not resp_e:
                        raise RuntimeError("Límite temporal de consultas alcanzado, vuelve a intentar.")

                    linea_fila = next((l.strip() for l in resp_e.text.splitlines() if l.strip().startswith("|") and "---" not in l and "NOM Aplicable" not in l), "")
                    if linea_fila:
                        filas_tabla.append(linea_fila)
                    else:
                        filas_tabla.append(f"| {f.name} | Revisar | N/A | ⚠️ | ⚠️ | ⚠️ | ⚠️ | ⚠️ | ⚠️ REVISAR | {resp_e.text[:120]} |")
                except Exception as err_e:
                    filas_tabla.append(f"| {f.name} | Error | N/A | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ ERROR | {err_e} |")
                finally:
                    gc.collect()
                    time.sleep(1.5)

            barra.empty()
            encabezado = (
                "### 📋 Dictamen Visual de Etiquetado por Producto\n\n"
                "| Archivo | SKU y Producto | NOM Aplicable | Denominación | Contenido Neto | País Origen | Importador / RFC | Ingredientes / Instructivo | Estatus | Acción Requerida / Qué Corregir |\n"
                "|---|---|---|---|---|---|---|---|---|---|"
            )
            dictamen_final_etiq = encabezado + "\n" + "\n".join(filas_tabla)
            supabase.table("importaciones").update({"revision_etiqueta_ia": dictamen_final_etiq}).eq("id", op["id"]).execute()
            st.rerun()
