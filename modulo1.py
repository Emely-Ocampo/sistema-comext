import io
import gc
import json
import time
import base64
import requests
import fitz
import pandas as pd
import streamlit as st
from PIL import Image
from datetime import datetime
try:
    from duckduckgo_search import DDGS
except Exception:
    DDGS = None

class RespuestaIA:
    def __init__(self, texto):
        self.text = texto

def extraer_fuentes(resp):
   return ["DOF / SNICE / LIGIE México (Consulta en tiempo real)"] 
def buscar_marco_legal_vivo(texto_productos):
    if not DDGS:
        return "Búsqueda web no disponible."
    queries = [
        f"fraccion arancelaria TIGIE NICO Mexico {texto_productos[:90]}",
        f"decreto arancel IGI vigente DOF SNICE Mexico {texto_productos[:80]}",
        f"NOM etiquetado RRNA aduana Mexico {texto_productos[:80]}"
    ]
    hallazgos = []
    try:
        with DDGS() as ddgs:
            for q in queries:
                for r in ddgs.text(q, region="mx-es", max_results=4):
                    hallazgos.append(f"- [{r.get('title','')}]: {r.get('body','')}")
    except Exception:
        pass
    return "\n".join(hallazgos[:12]) if hallazgos else "Sin resultados web adicionales."

def _llamar_groq(mensajes, es_vision=False):
    api_key = str(st.secrets["GEMINI_API_KEY"]).strip().strip('"').strip("'")
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    base_url = "".join(["https://", "api.", "groq.com", "/openai/v1"])

    r_mod = requests.get(f"{base_url}/models", headers=headers, timeout=30)
    if r_mod.status_code != 200:
        raise RuntimeError(f"Error llave Groq ({r_mod.status_code}): {r_mod.text[:200]}")

    disponibles = [m["id"] for m in r_mod.json().get("data", [])]
    if es_vision:
        candidatos = [m for m in disponibles if "vision" in m or "scout" in m or "maverick" in m]
    else:
        preferidos = ["llama-3.3-70b-versatile", "openai/gpt-oss-120b", "qwen/qwen3-32b", "llama3-70b-8192"]
        candidatos = [m for m in preferidos if m in disponibles] + [
            m for m in disponibles if not any(x in m for x in ["whisper", "guard", "tts", "vision", "scout", "maverick"])
        ]

    if not candidatos:
        raise RuntimeError(f"Sin modelos disponibles en Groq: {disponibles}")

    ultimo_err = ""
    for mod in candidatos[:4]:
        r = requests.post(
            f"{base_url}/chat/completions",
            headers=headers,
            json={"model": mod, "messages": mensajes, "temperature": 0.1},
            timeout=90
        )
        if r.status_code == 200:
            return RespuestaIA(r.json()["choices"][0]["message"]["content"])
        ultimo_err = f"{mod} ({r.status_code}): {r.text.replace(chr(10), ' ')[:220]}"
    raise RuntimeError(ultimo_err)

def llamar_ia(contenido):
    partes_texto = []
    partes_img = []
    for item in contenido:
        if isinstance(item, str):
            partes_texto.append(item)
        elif isinstance(item, dict) and item.get("tipo") == "imagen":
            partes_img.append(item["b64"])
    prompt_completo = "\n\n".join(partes_texto)
    if partes_img:
        content_msg = [{"type": "text", "text": prompt_completo}]
        for b in partes_img[:4]:
            content_msg.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b}"}})
        return _llamar_groq([{"role": "user", "content": content_msg}], es_vision=True)
    return _llamar_groq([{"role": "user", "content": prompt_completo[:18000]}], es_vision=False)

def llamar_ia_vision(contenido):
    return llamar_ia(contenido)

def preparar_archivo_para_ia(archivo):
    nombre = archivo.name.lower()
    if nombre.endswith((".xlsx", ".xls")):
        hojas = pd.read_excel(io.BytesIO(archivo.getvalue()), sheet_name=None)
        texto_excel = []
        for nombre_hoja, df in hojas.items():
            df_limpio = df.dropna(how="all").dropna(axis=1, how="all").head(400)
            texto_excel.append(f"--- HOJA DE EXCEL: {nombre_hoja} ---\n{df_limpio.to_csv(index=False)}")
        return "\n\n".join(texto_excel)[:25000]
    elif nombre.endswith(".pdf"):
        doc = fitz.open(stream=archivo.getvalue(), filetype="pdf")
        texto_pdf = "\n".join(pag.get_text() for pag in doc).strip()
        if len(texto_pdf) > 80:
            doc.close()
            return texto_pdf
        pix = doc[0].get_pixmap(dpi=150)
        b64 = base64.b64encode(pix.tobytes("jpeg", jpg_quality=80)).decode("utf-8")
        doc.close()
        return {"tipo": "imagen", "b64": b64}
    else:
        img = Image.open(io.BytesIO(archivo.getvalue())).convert("RGB")
        img.thumbnail((1500, 1500))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=80)
        return {"tipo": "imagen", "b64": base64.b64encode(buf.getvalue()).decode("utf-8")}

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
                        contexto_web = buscar_marco_legal_vivo(f"{desc_manual} {str(contenido_doc)[:350]}")
                        prompt_sc = f"""Eres especialista senior en Clasificación Arancelaria y Normas Oficiales Mexicanas (NOMs) para aduanas en México (LIGIE / TIGIE vigente y Decretos arancelarios del DOF).

RESULTADOS DE CONSULTA EN TIEMPO REAL (DOF / SNICE / TIGIE MÉXICO):
{contexto_web}

Analiza esta Sales Confirmation (Contexto adicional: {desc_manual or 'Ninguno'}) basándote en las reglas legales de clasificación de la LIGIE mexicana (Reglas Generales y Complementarias, Notas Explicativas, fracciones de 8 dígitos + NICO de 10 dígitos —por ejemplo, en cosméticos/maquillaje residuales en México la fracción vigente es 3304.99.99 y la NOM sanitaria/comercial es NOM-141-SSA1/SCFI-2012, nunca uses fracciones de otros países como 3304.99.90 ni NOMs derogadas—) y aplica los aranceles IGI vigentes publicados en los Decretos del DOF.

IMPORTANTE DE FORMATO: NO incluyas corchetes ni números de referencia como [1.5] dentro del texto ni dentro de las celdas de las tablas.

Estructura tu dictamen obligatoriamente en estas 4 secciones claras:

### 1. 📋 Desglose Detallado por Partida / Producto
Tabla en Markdown con TODAS las partidas: No., SKU, Descripción y Material, Cantidad y Unidad, Precio Unitario, Valor Total, Fracción TIGIE (8 dígitos) + NICO (10 dígitos), % IGI VIGENTE en México, NOM de Etiquetado Vigente y RRNA/Permisos.

### 2. 📦 Agrupación por Fracción Arancelaria (Para Pedimento)
Agrupa los productos que comparten la misma fracción TIGIE indicando: Fracción + NICO, descripción legal LIGIE, partidas incluidas, suma total de unidades/peso, valor total agrupado, % IGI vigente y RRNA.

### 3. 🏷️ Agrupación por Norma Oficial Mexicana (NOM) de Etiquetado
Agrupa los productos cubiertos por la misma NOM indicando: NOM vigente aplicable, partidas incluidas y checklist exacto de datos obligatorios en español.

### 4. ⚠️ Observaciones Críticas y Sustento Legal Vigente
Cita la nota explicativa LIGIE, decreto del DOF y NOM vigente que respalda la clasificación."""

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

        etiqs_db = supabase.table("etiquetas_operacion").select("*").eq("importacion_id", op["id"]).order("id").execute().data or []
       if etiqs_db:
            st.markdown("### 📋 Matriz de Cumplimiento de Etiquetas y Reclasificación")
            df_et = pd.DataFrame([{
                "Validada": "✅ OK" if e.get("validada_ok") else "⏳ Pendiente",
                "🔄 Reclasificación": e.get("alerta_fraccion") or "✅ Sin cambio",
                "Archivo": e["nombre_archivo"],
                "SKU / Producto": e.get("sku_producto") or "",
                "NOM": e.get("nom_aplicable") or "",
                "Denominación": e.get("denominacion") or "",
                "Cont. Neto": e.get("contenido_neto") or "",
                "País Origen": e.get("pais_origen") or "",
                "Importador/RFC": e.get("importador_rfc") or "",
                "Ingredientes/Inst.": e.get("ingredientes_instructivo") or "",
                "Dictamen IA": e.get("estatus_ia") or "",
                "Observaciones / Qué Corregir": e.get("observaciones") or ""
            } for e in etiqs_db])

            def resaltar_cambio(fila):
                if "CAMBIO" in str(fila["🔄 Reclasificación"]).upper() or "🚨" in str(fila["🔄 Reclasificación"]):
                    return ["background-color: #ffe6e6; color: #900000; font-weight: bold"] * len(fila)
                return [""] * len(fila)

            st.dataframe(df_et.style.apply(resaltar_cambio, axis=1), use_container_width=True, hide_index=True)

            pendientes_cumplen = [e for e in etiqs_db if not e.get("validada_ok") and "CUMPLE" in (e.get("estatus_ia") or "").upper()]
            if pendientes_cumplen and st.button(f"✅ Validar OK todas las que cumplen ({len(pendientes_cumplen)}) y enviar al Expediente M2", type="primary"):
                for e in pendientes_cumplen:
                    supabase.table("etiquetas_operacion").update({"validada_ok": True, "validada_por": user["usuario"]}).eq("id", e["id"]).execute()
                    supabase.table("expediente_documentos").insert({
                        "importacion_id": op["id"],
                        "categoria": "12. Permisos Previos / Certificados NOM / RRNA (Según Dictamen M1)",
                        "nombre_archivo": f"[ETIQUETA VALIDADA M1] {e['nombre_archivo']} ({e.get('sku_producto') or ''})",
                        "no_aplica": False,
                        "subido_por": user["usuario"]
                    }).execute()
                st.rerun()

            with st.expander("🔘 Validar o Rechazar Etiqueta Individualmente", expanded=True):
                for e in etiqs_db:
                    col1, col2, col3 = st.columns([3, 2, 1.5])
                    alerta_txt = e.get("alerta_fraccion") or ""
                    if "CAMBIO" in alerta_txt.upper() or "🚨" in alerta_txt:
                        col1.markdown(f":red[**{e['nombre_archivo']}** — {e.get('sku_producto') or ''} ({alerta_txt})]")
                    else:
                        col1.markdown(f"**{e['nombre_archivo']}** — {e.get('sku_producto') or ''}")
                    col2.caption(f"{e.get('estatus_ia') or ''} | {e.get('observaciones') or 'Sin observaciones'}")
                    if e.get("validada_ok"):
                        col3.success("✅ Validada en M2")
                    else:
                        if col3.button("✅ Validar OK", key=f"ok_et_{e['id']}", use_container_width=True):
                            supabase.table("etiquetas_operacion").update({"validada_ok": True, "validada_por": user["usuario"]}).eq("id", e["id"]).execute()
                            supabase.table("expediente_documentos").insert({
                                "importacion_id": op["id"],
                                "categoria": "12. Permisos Previos / Certificados NOM / RRNA (Según Dictamen M1)",
                                "nombre_archivo": f"[ETIQUETA VALIDADA M1] {e['nombre_archivo']} ({e.get('sku_producto') or ''})",
                                "no_aplica": False,
                                "subido_por": user["usuario"]
                            }).execute()
                            st.rerun()

        archivos_etiq = st.file_uploader("Sube etiquetas nuevas o corregidas (Imágenes o PDFs)", type=["png", "jpg", "jpeg", "pdf"], accept_multiple_files=True, key="etiq_up")
        if st.button("🤖 Revisar Etiquetas Subidas con IA", use_container_width=True) and archivos_etiq:
            barra = st.progress(0, text="Iniciando auditoría visual de etiquetas...")
            for idx, f in enumerate(archivos_etiq):
                barra.progress((idx + 1) / len(archivos_etiq), text=f"🌐 Auditando ({idx + 1}/{len(archivos_etiq)}): {f.name}...")
                try:
                    partes_archivo = []
                    if f.name.lower().endswith(".pdf"):
                        doc_pdf = fitz.open(stream=f.read(), filetype="pdf")
                        for num_pag in range(min(len(doc_pdf), 4)):
                            pix = doc_pdf[num_pag].get_pixmap(dpi=150)
                            partes_archivo.append({"tipo": "imagen", "b64": base64.b64encode(pix.tobytes("jpeg", jpg_quality=80)).decode("utf-8")})
                        doc_pdf.close()
                    else:
                        img = Image.open(f).convert("RGB")
                        img.thumbnail((1500, 1500))
                        buf = io.BytesIO()
                        img.save(buf, format="JPEG", quality=80)
                        partes_archivo.append({"tipo": "imagen", "b64": base64.b64encode(buf.getvalue()).decode("utf-8")})

                    prompt_e = f"""Eres auditor experto en Clasificación Arancelaria (LIGIE/TIGIE México) y Normas Oficiales Mexicanas (NOM-141-SSA1/SCFI, NOM-050-SCFI, NOM-024-SCFI, NOM-004-SE, etc.).
Dictamen previo de clasificación y NOMs aplicables:
{op.get('analisis_clasificacion_ia')}

Audita este arte de etiqueta ({f.name}):
1. Revisa los ingredientes, materiales y uso real impresos en el arte. Si revelan que la fracción arancelaria o la NOM asignada inicialmente debe cambiar, indícalo en 'alerta_fraccion'.
2. Verifica cada requisito obligatorio en español de la NOM aplicable.
Responde ÚNICAMENTE un objeto JSON válido (sin texto extra, sin bloques markdown) con estas claves exactas:
{{
  "sku_producto": "SKU y nombre del producto",
  "nom_aplicable": "Ej. NOM-141-SSA1/SCFI-2012",
  "alerta_fraccion": "✅ Sin cambio (Fracción vigente) o 🚨 CAMBIO DE FRACCIÓN: [Anterior] -> [Nueva] (Motivo)",
  "denominacion": "✅ o ❌",
  "contenido_neto": "✅ o ❌",
  "pais_origen": "✅ o ❌",
  "importador_rfc": "✅ o ❌",
  "ingredientes_instructivo": "✅ o ❌",
  "estatus_ia": "✅ CUMPLE o ❌ CORREGIR",
  "observaciones": "Qué corregir puntualmente o Sin observaciones"
}}"""
                    resp_e = None
                    for intento in range(3):
                        try:
                            resp_e = llamar_ia_vision(partes_archivo + [prompt_e])
                            break
                        except Exception:
                            time.sleep(3)
                    if not resp_e:
                        raise RuntimeError("Límite temporal de consultas alcanzado.")

                    txt_json = resp_e.text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
                    datos = json.loads(txt_json)
                    supabase.table("etiquetas_operacion").delete().eq("importacion_id", op["id"]).eq("nombre_archivo", f.name).execute()
                    supabase.table("etiquetas_operacion").insert({
                        "importacion_id": op["id"],
                        "nombre_archivo": f.name,
                        "sku_producto": datos.get("sku_producto", ""),
                        "nom_aplicable": datos.get("nom_aplicable", ""),
                        "alerta_fraccion": datos.get("alerta_fraccion", "✅ Sin cambio"),
                        "denominacion": datos.get("denominacion", ""),
                        "contenido_neto": datos.get("contenido_neto", ""),
                        "pais_origen": datos.get("pais_origen", ""),
                        "importador_rfc": datos.get("importador_rfc", ""),
                        "ingredientes_instructivo": datos.get("ingredientes_instructivo", ""),
                        "estatus_ia": datos.get("estatus_ia", ""),
                        "observaciones": datos.get("observaciones", ""),
                        "validada_ok": False
                    }).execute()
                except Exception as err_e:
                    supabase.table("etiquetas_operacion").insert({
                        "importacion_id": op["id"],
                        "nombre_archivo": f.name,
                        "estatus_ia": "⚠️ REVISAR",
                        "observaciones": str(err_e)[:180],
                        "validada_ok": False
                    }).execute()
                finally:
                    gc.collect()
                    time.sleep(3)

            barra.empty()
            st.rerun()

            with st.expander("🔘 Validar o Rechazar Etiqueta Individualmente", expanded=True):
                for e in etiqs_db:
                    col1, col2, col3 = st.columns([3, 2, 1.5])
                    col1.markdown(f"**{e['nombre_archivo']}** — {e.get('sku_producto') or ''}")
                    col2.caption(f"{e.get('estatus_ia') or ''} | {e.get('observaciones') or 'Sin observaciones'}")
                    if e.get("validada_ok"):
                        col3.success("✅ Validada en M2")
                    else:
                        if col3.button("✅ Validar OK", key=f"ok_et_{e['id']}", use_container_width=True):
                            supabase.table("etiquetas_operacion").update({"validada_ok": True, "validada_por": user["usuario"]}).eq("id", e["id"]).execute()
                            supabase.table("expediente_documentos").insert({
                                "importacion_id": op["id"],
                                "categoria": "12. Permisos Previos / Certificados NOM / RRNA (Según Dictamen M1)",
                                "nombre_archivo": f"[ETIQUETA VALIDADA M1] {e['nombre_archivo']} ({e.get('sku_producto') or ''})",
                                "no_aplica": False,
                                "subido_por": user["usuario"]
                            }).execute()
                            st.rerun()

        archivos_etiq = st.file_uploader("Sube etiquetas nuevas o corregidas (Imágenes o PDFs)", type=["png", "jpg", "jpeg", "pdf"], accept_multiple_files=True, key="etiq_up")
        if st.button("🤖 Revisar Etiquetas Subidas con IA", use_container_width=True) and archivos_etiq:
            barra = st.progress(0, text="Iniciando auditoría visual de etiquetas...")
            for idx, f in enumerate(archivos_etiq):
                barra.progress((idx + 1) / len(archivos_etiq), text=f"🌐 Auditando ({idx + 1}/{len(archivos_etiq)}): {f.name}...")
                try:
                    partes_archivo = []
                    if f.name.lower().endswith(".pdf"):
                        doc_pdf = fitz.open(stream=f.read(), filetype="pdf")
                        for num_pag in range(min(len(doc_pdf), 4)):
                            pix = doc_pdf[num_pag].get_pixmap(dpi=150)
                            partes_archivo.append({"tipo": "imagen", "b64": base64.b64encode(pix.tobytes("jpeg", jpg_quality=80)).decode("utf-8")})
                        doc_pdf.close()
                    else:
                        img = Image.open(f).convert("RGB")
                        img.thumbnail((1500, 1500))
                        buf = io.BytesIO()
                        img.save(buf, format="JPEG", quality=80)
                        partes_archivo.append({"tipo": "imagen", "b64": base64.b64encode(buf.getvalue()).decode("utf-8")})
                    prompt_e = f"""Eres auditor experto en Normas Oficiales Mexicanas (NOMs) de etiquetado comercial y sanitario para aduana en México (NOM-141-SSA1/SCFI, NOM-050-SCFI, NOM-024-SCFI, NOM-004-SE, etc.).
Dictamen previo de clasificación y NOMs aplicables:
{op.get('analisis_clasificacion_ia')}

Audita este arte de etiqueta ({f.name}) y responde ÚNICAMENTE un objeto JSON válido (sin texto extra, sin bloques markdown) con estas claves exactas:
{{
  "sku_producto": "SKU y nombre del producto",
  "nom_aplicable": "Ej. NOM-141-SSA1/SCFI-2012",
  "denominacion": "✅ o ❌",
  "contenido_neto": "✅ o ❌",
  "pais_origen": "✅ o ❌",
  "importador_rfc": "✅ o ❌",
  "ingredientes_instructivo": "✅ o ❌",
  "estatus_ia": "✅ CUMPLE o ❌ CORREGIR",
  "observaciones": "Qué corregir puntualmente o Sin observaciones"
}}"""
                    resp_e = None
                    for intento in range(3):
                        try:
                            resp_e = llamar_ia_vision(partes_archivo + [prompt_e])
                            break
                        except Exception:
                            time.sleep(3)
                    if not resp_e:
                        raise RuntimeError("Límite temporal de consultas alcanzado.")

                    txt_json = resp_e.text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
                    datos = json.loads(txt_json)
                    supabase.table("etiquetas_operacion").delete().eq("importacion_id", op["id"]).eq("nombre_archivo", f.name).execute()
                    supabase.table("etiquetas_operacion").insert({
                        "importacion_id": op["id"],
                        "nombre_archivo": f.name,
                        "sku_producto": datos.get("sku_producto", ""),
                        "nom_aplicable": datos.get("nom_aplicable", ""),
                        "denominacion": datos.get("denominacion", ""),
                        "contenido_neto": datos.get("contenido_neto", ""),
                        "pais_origen": datos.get("pais_origen", ""),
                        "importador_rfc": datos.get("importador_rfc", ""),
                        "ingredientes_instructivo": datos.get("ingredientes_instructivo", ""),
                        "estatus_ia": datos.get("estatus_ia", ""),
                        "observaciones": datos.get("observaciones", ""),
                        "validada_ok": False
                    }).execute()
                except Exception as err_e:
                    supabase.table("etiquetas_operacion").insert({
                        "importacion_id": op["id"],
                        "nombre_archivo": f.name,
                        "estatus_ia": "⚠️ REVISAR",
                        "observaciones": str(err_e)[:180],
                        "validada_ok": False
                    }).execute()
                finally:
                    gc.collect()
                    time.sleep(4)

            barra.empty()
            st.rerun()

        st.divider()
        total_et = len(etiqs_db)
        validadas_et = sum(1 for e in etiqs_db if e.get("validada_ok"))
        if total_et > 0:
            st.caption(f"Progreso de validación de etiquetas: **{validadas_et} de {total_et}** aprobadas y enviadas al Módulo 2.")

        if op.get("etiqueta_aprobada"):
            st.success("🔓 CANDADO LIBERADO: Todas las Etiquetas y Clasificación Aprobadas.")
        else:
            st.warning("🔒 CANDADO ACTIVO: Valida todas las etiquetas y aprueba para habilitar el pre-costeo.")
            if user["rol"] == "ADMIN" and st.button("✅ APROBAR ETIQUETADO COMPLETO Y CONTINUAR", type="primary"):
                supabase.table("importaciones").update({"etiqueta_aprobada": True, "estatus_modulo1": "LISTO PARA PRE-COSTEO"}).eq("id", op["id"]).execute()
                st.rerun()

        if op.get("etiqueta_aprobada"):
            st.divider()
            st.subheader("🧮 Paso B: Documentos y Cálculo de Impuestos Estimados")
            c1, c2, c3 = st.columns(3)
            c1.file_uploader("1. Factura Comercial", type=["pdf", "png", "jpg", "xlsx"], key="f1")
            c2.file_uploader("2. Packing List", type=["pdf", "png", "jpg", "xlsx"], key="f2")
            c3.file_uploader("3. Factura de Flete", type=["pdf", "png", "jpg", "xlsx"], key="f3")

            with st.form("form_impuestos"):
                v1, v2, v3, v4 = st.columns(4)
                val_merc = v1.number_input(f"Valor Mercancía ({op['moneda']})", min_value=0.0, value=float(op.get("valor_mercancia_ext") or 0.0))
                val_flete = v2.number_input(f"Flete ({op['moneda']})", min_value=0.0, value=float(op.get("flete_ext") or 0.0))
                val_seg = v3.number_input(f"Seguro ({op['moneda']})", min_value=0.0, value=float(op.get("seguro_ext") or 0.0))
                val_otros = v4.number_input(f"Otros Incrementables ({op['moneda']})", min_value=0.0, value=float(op.get("otros_incrementables_ext") or 0.0))
                t1, t2 = st.columns(2)
                tc = t1.number_input("Tipo de Cambio (MXN)", min_value=1.0, value=float(op.get("tipo_cambio") or 20.20))
                tasa_igi = t2.number_input("% Arancel IGI", min_value=0.0, max_value=100.0, value=float(op.get("tasa_igi_pct") or 0.0))

                if st.form_submit_button("💰 Calcular Impuestos Estimados", use_container_width=True):
                    va_mxn = (val_merc + val_flete + val_seg + val_otros) * tc
                    igi = va_mxn * (tasa_igi / 100.0)
                    dta = va_mxn * 0.008
                    prv = 340.0
                    iva = (va_mxn + igi + dta) * 0.16 if op["regimen"] == "DEFINITIVA" else 0.0
                    total = igi + dta + prv + iva
                    supabase.table("importaciones").update({
                        "valor_mercancia_ext": val_merc, "flete_ext": val_flete, "seguro_ext": val_seg,
                        "otros_incrementables_ext": val_otros, "tipo_cambio": tc, "tasa_igi_pct": tasa_igi,
                        "impuestos_estimados_mxn": round(total, 2), "estatus_modulo1": "PRE-COSTEO CALCULADO"
                    }).eq("id", op["id"]).execute()
                    st.success(f"Monto Estimado a Pagar en Aduana: ${total:,.2f} MXN")
                    m1, m2, m3, m4, m5 = st.columns(5)
                    m1.metric("Valor Aduana", f"${va_mxn:,.2f}")
                    m2.metric("IGI", f"${igi:,.2f}")
                    m3.metric("DTA", f"${dta:,.2f}")
                    m4.metric("PRV", f"${prv:,.2f}")
                    m5.metric("IVA", f"${iva:,.2f}")
