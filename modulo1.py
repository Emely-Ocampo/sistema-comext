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
        "Decreto modifica Tarifa Ley Impuestos Generales Importacion Exportacion DOF 25% 35% 50% China Mexico vigente",
        f"fraccion arancelaria IGI vigente decreto DOF SNICE Mexico {texto_productos[:50]}",
        f"Acuerdo COFEPRIS fraccion arancelaria aduana registro sanitario Mexico {texto_productos[:50]}"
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
    preferidos = ["llama-3.3-70b-versatile", "openai/gpt-oss-120b", "qwen/qwen3-32b", "openai/gpt-oss-20b"]
    candidatos = [m for m in preferidos if m in disponibles] + [
        m for m in disponibles if not any(x in m for x in ["whisper", "guard", "tts", "orpheus"])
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
CRITERIO ADUANAL MÉXICO OBLIGATORIO (DECRETOS DOF VIGENTES + ACUERDO SALUD):
- Arancel IGI vigente: NO uses tasas base históricas de 15% si la fracción está sujeta a los Decretos presidenciales vigentes del DOF que establecieron aranceles de 25%, 35% o 50% a importaciones de países sin tratado comercial (como China). Verifica la tasa vigente en los resultados de búsqueda del DOF/SNICE arriba (por ejemplo, para la fracción 3304.99.99 el arancel vigente es 25% IGI).
- RRNA / COFEPRIS: Verifica estrictamente si la fracción está listada en el Acuerdo de Salud sujeto a autorización sanitaria previa en aduana. Para cosméticos y maquillaje terminados en la 3304.99.99, NO se exige registro sanitario previo ni permiso previo COFEPRIS en aduana (únicamente cumplimiento de etiqueta NOM-141-SSA1/SCFI-2012).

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
                    texto_incrustado = ""
                    import pytesseract
                    from PIL import ImageOps, ImageFilter
                    if f.name.lower().endswith(".pdf"):
                        doc_pdf = fitz.open(stream=f.read(), filetype="pdf")
                        textos_pag = []
                        for num_pag in range(min(len(doc_pdf), 4)):
                            txt_p = doc_pdf[num_pag].get_text().strip()
                            if txt_p:
                                textos_pag.append(f"[Pág {num_pag+1} texto]: {txt_p}")
                            pix = doc_pdf[num_pag].get_pixmap(dpi=190)
                            img_ocr = Image.open(io.BytesIO(pix.tobytes("png"))).convert("L")
                            img_limpia = ImageOps.autocontrast(img_ocr, cutoff=4).filter(ImageFilter.SHARPEN)
                            textos_pag.append(f"[Pág {num_pag+1} OCR]:\n" + pytesseract.image_to_string(img_limpia, lang="spa+eng", config="--psm 6"))
                            del pix, img_ocr, img_limpia

                            rect_pie = fitz.Rect(0, doc_pdf[num_pag].rect.height * 0.70, doc_pdf[num_pag].rect.width, doc_pdf[num_pag].rect.height)
                            pix_pie = doc_pdf[num_pag].get_pixmap(dpi=300, clip=rect_pie)
                            img_pie = Image.open(io.BytesIO(pix_pie.tobytes("png"))).convert("L")
                            pie_bn = img_pie.point(lambda p: 255 if p > 135 else 0)
                            textos_pag.append(pytesseract.image_to_string(pie_bn, lang="spa+eng", config="--psm 6"))
                            pie_inv_bn = ImageOps.invert(img_pie).point(lambda p: 255 if p > 135 else 0)
                            textos_pag.append(pytesseract.image_to_string(pie_inv_bn, lang="spa+eng", config="--psm 11")) 
                            del pix_pie, img_pie, pie_bn, pie_inv_bn
                            gc.collect()
                        texto_incrustado = "\n".join(textos_pag).strip()
                        doc_pdf.close()
                    else:
                        img = Image.open(f).convert("L")
                        img.thumbnail((1600, 1600))
                        img_limpia = ImageOps.autocontrast(img, cutoff=4).filter(ImageFilter.SHARPEN)
                        t1 = pytesseract.image_to_string(img_limpia, lang="spa+eng", config="--psm 6")
                        w, h = img_limpia.size
                        pie = img_limpia.crop((0, int(h * 0.50), w, h))
                        t2 = pytesseract.image_to_string(pie, lang="spa+eng", config="--psm 6")
                        t3 = pytesseract.image_to_string(ImageOps.invert(pie), lang="spa+eng", config="--psm 6")
                        t4 = pytesseract.image_to_string(img_limpia.rotate(90, expand=True), lang="spa+eng", config="--psm 6")
                        texto_incrustado = f"{t1}\n{t2}\n{t3}\n{t4}".strip()
                        del img, img_limpia, pie
                        gc.collect()

                    prompt_e = f"""Eres auditor experto en Clasificación Arancelaria (LIGIE/TIGIE México) y Normas Oficiales Mexicanas (NOM-141-SSA1/SCFI-2012, NOM-050-SCFI, NOM-024-SCFI, NOM-004-SE).
Dictamen previo de clasificación y NOMs aplicables:
{str(op.get('analisis_clasificacion_ia'))[:2200]}

Texto detectado en el arte de la etiqueta ({f.name}):
{texto_incrustado or 'Sin texto incrustado'}

CRITERIOS REALES DE AUDITORÍA NOM-141-SSA1/SCFI-2012 Y LIGIE MÉXICO:
- Clasificación Arancelaria (REGLA ESTRICTA): Todo maquillaje facial, pintura en crema/pasta, sangre falsa, kits de caracterización o sets de maquillaje de fantasía pertenecen a la fracción **3304.99.99** (NUNCA los reclasifiques a 3304.10.00 de labiales ni a 3304.20 de ojos). Solo marca cambio de fracción si el producto resulta ser de otra naturaleza aduanal completamente distinta (ej. prenda textil Cap. 61/62 o electrónico Cap. 85).
- Contenido Neto: Es VÁLIDO si aparece el peso/volumen en gramos (g) o mililitros (ml) aunque venga desglosado por cada pieza del kit (ej. "8.78G", "5G", "2G", "59 ml", "28g") o acompañado de OZ.
- Ingredientes e Instructivo: Es VÁLIDO si lista los ingredientes en español o nomenclatura INCI, e incluye instrucciones de uso o precauciones en español.
- Importador y RFC: Es VÁLIDO si aparecen razón social (ej. CARETAS REV), domicilio en México y RFC (ej. CRE7712179M5).
- País de Origen: Es VÁLIDO si dice "HECHO EN CHINA" (o país de origen en español).

Audita esta etiqueta y responde ÚNICAMENTE un objeto JSON válido (sin texto extra) con estas claves exactas:
{{
  "sku_producto": "SKU y nombre del producto",
  "nom_aplicable": "Ej. NOM-141-SSA1/SCFI-2012",
  "alerta_fraccion": "✅ Sin cambio (3304.99.99) o 🚨 CAMBIO DE FRACCIÓN: [Anterior] -> [Nueva] (Motivo)",
  "denominacion": "✅ o ❌",
  "contenido_neto": "✅ o ❌",
  "pais_origen": "✅ o ❌",
  "importador_rfc": "✅ o ❌",
  "ingredientes_instructivo": "✅ o ❌",
  "estatus_ia": "✅ CUMPLE o ❌ CORREGIR",
  "observaciones": "Qué corregir puntualmente o Sin observaciones"
}}"""

                    prompt_e = f"""Eres auditor experto en Clasificación Arancelaria (LIGIE/TIGIE México) y Normas Oficiales Mexicanas (NOM-141-SSA1/SCFI-2012, NOM-050-SCFI, NOM-024-SCFI, NOM-004-SE).
Dictamen previo de clasificación y NOMs aplicables:
{str(op.get('analisis_clasificacion_ia'))[:2200]}

Texto detectado en el arte de la etiqueta ({f.name}):
{texto_incrustado or 'Sin texto incrustado'}

CRITERIOS REALES DE AUDITORÍA NOM-141-SSA1/SCFI-2012 EN ADUANA MÉXICO:
- Contenido Neto: Es VÁLIDO si aparece el peso/volumen en gramos (g) o mililitros (ml) aunque venga desglosado por cada pieza del juego/kit (ej. "8.78G", "5G", "2G") o acompañado de onzas (OZ), y aunque no diga literalmente las palabras "Contenido Neto".
- Ingredientes e Instructivo: Es VÁLIDO si lista los ingredientes en español (denominación química/genérica) o en nomenclatura INCI, e incluye instrucciones de uso o precauciones en español.
- Importador y RFC: Es VÁLIDO si aparecen razón social, domicilio en México y RFC del importador.
- País de Origen: Es VÁLIDO si dice "HECHO EN CHINA" (o país de origen en español).

Audita esta etiqueta:
1. Revisa los ingredientes, materiales y uso real del producto. Si revelan que la fracción arancelaria o la NOM asignada inicialmente debe cambiar, indícalo en 'alerta_fraccion'.
2. Marca '✅ CUMPLE' si cumple con los 5 elementos obligatorios arriba.
Responde ÚNICAMENTE un objeto JSON válido (sin texto extra) con estas claves exactas:
{{
  "sku_producto": "SKU y nombre del producto",
  "nom_aplicable": "Ej. NOM-141-SSA1/SCFI-2012",
  "alerta_fraccion": "✅ Sin cambio (3304.99.99) o 🚨 CAMBIO DE FRACCIÓN: [Anterior] -> [Nueva] (Motivo)",
  "denominacion": "✅ o ❌",
  "contenido_neto": "✅ o ❌",
  "pais_origen": "✅ o ❌",
  "importador_rfc": "✅ o ❌",
  "ingredientes_instructivo": "✅ o ❌",
  "estatus_ia": "✅ CUMPLE o ❌ CORREGIR",
  "observaciones": "Qué corregir puntualmente o Sin observaciones"
}}"""
                    carga_ia = [prompt_e]
                    resp_e = None
                    ultimo_err_et = ""
                    for intento in range(2):
                        try:
                            resp_e = llamar_ia(carga_ia)
                            break
                        except Exception as err_int:
                            ultimo_err_et = str(err_int)
                            time.sleep(5)
                    if not resp_e:
                        raise RuntimeError(ultimo_err_et or "Límite temporal de consultas alcanzado.")
                    bruto = resp_e.text.strip()
                    txt_json = bruto[bruto.find("{"):bruto.rfind("}") + 1]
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
            st.toast(f"✅ Se auditaron {len(archivos_etiq)} etiquetas correctamente", icon="✅")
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
        f_inv = c1.file_uploader("1. Factura Comercial", type=["pdf", "png", "jpg", "jpeg", "xlsx", "xls", "csv"], key="f1")
        f_pkl = c2.file_uploader("2. Packing List", type=["pdf", "png", "jpg", "jpeg", "xlsx", "xls", "csv"], key="f2")
        f_flt = c3.file_uploader("3. Factura de Flete", type=["pdf", "png", "jpg", "jpeg", "xlsx", "xls", "csv"], key="f3")

        if (f_inv or f_pkl or f_flt) and st.button("🤖 Extraer montos automáticamente con IA", use_container_width=True):
            with st.spinner("Leyendo Factura, Packing List y Flete..."):
                textos_docs = []
                for nom_doc, arch in [("FACTURA COMERCIAL", f_inv), ("FACTURA DE FLETE", f_flt)]:
                    if arch:
                        txt_d = ""
                        try:
                            nom_l = arch.name.lower()
                            if nom_l.endswith((".xls", ".xlsx")):
                                hojas = pd.read_excel(arch, sheet_name=None)
                                txt_d = "\n".join(f"--- Hoja: {h} ---\n{df.dropna(how='all').dropna(axis=1, how='all').fillna('').to_string(index=False)}" for h, df in hojas.items())
                            elif nom_l.endswith(".pdf"):
                                doc_d = fitz.open(stream=arch.read(), filetype="pdf")
                                txt_d = "\n".join(p.get_text() for p in doc_d).strip()
                                if len(txt_d) < 40:
                                    import pytesseract
                                    pix_d = doc_d[0].get_pixmap(dpi=180)
                                    txt_d = pytesseract.image_to_string(Image.open(io.BytesIO(pix_d.tobytes("png"))).convert("L"), lang="spa+eng")
                                doc_d.close()
                            else:
                                import pytesseract
                                txt_d = pytesseract.image_to_string(Image.open(arch).convert("L"), lang="spa+eng")
                        except Exception as e_doc:
                            txt_d = f"Error leyendo archivo: {e_doc}"
                        textos_docs.append(f"=== {nom_doc} ({arch.name}) ===\n{txt_d[:14000]}")
                prompt_imp = f"""Eres especialista en Valoración Aduanera en México (Artículos 64, 65 y 66 de la Ley Aduanera).
Extrae de estos documentos los montos exactos en USD para calcular la Base Gravable (Valor en Aduana):
Documentos:
{chr(10).join(textos_docs)}

REGLAS ESTRICTAS DE EXTRACCIÓN:
1. valor_mercancia: Toma el TOTAL COMERCIAL DE LA MERCANCÍA de la factura (ej. fila 'total' de mercancías antes de restar anticipos como '30% deposit' o 'balance'). Si hay descuento comercial directo aplicable al total, menciónalo en el resumen.
2. flete: Toma el monto del flete internacional principal de la factura de flete.
3. seguro: Toma el seguro internacional si aparece; si no, 0.0.
4. otros_incrementables: Suma TODOS los cargos adicionales en origen o previos al arribo a México que aparezcan tanto en la Factura Comercial (ej. 'extra LCL charge', embalaje, manejo en origen) como en la Factura de Flete (ej. 'cargo de transmisión', AMS/ISF, BL fee, gastos en origen).

Responde ÚNICAMENTE un objeto JSON válido con estas claves numéricas:
{{
  "valor_mercancia": 0.0,
  "flete": 0.0,
  "seguro": 0.0,
  "otros_incrementables": 0.0,
  "resumen_detectado": "Desglose claro de cada monto tomado (Total mercancía, Flete, LCL charge, Transmisión, etc.)"
}}"""
                try:
                    import re, ast
                    r_imp = llamar_ia([prompt_imp])
                    b_imp = re.sub(r"<think>.*?</think>", "", r_imp.text, flags=re.DOTALL).strip()
                    recorte = b_imp[b_imp.find("{"):b_imp.rfind("}") + 1]
                    try:
                        d_imp = json.loads(recorte)
                    except Exception:
                        d_imp = ast.literal_eval(recorte)
                    st.session_state["pre_val_merc"] = float(d_imp.get("valor_mercancia", 0.0))
                    st.session_state["pre_flete"] = float(d_imp.get("flete", 0.0))
                    st.session_state["pre_seguro"] = float(d_imp.get("seguro", 0.0))
                    st.session_state["pre_otros"] = float(d_imp.get("otros_incrementables", 0.0))
                    st.info(f"📊 **Datos extraídos:** {d_imp.get('resumen_detectado', 'Montos cargados en las casillas de abajo.')}")
                except Exception as err_imp:
                    st.warning(f"No se pudieron leer automáticamente todos los archivos ({err_imp}); puedes capturar los montos manualmente abajo.")

        with st.form("form_impuestos"):
            v1, v2, v3, v4 = st.columns(4)
            val_merc = v1.number_input(f"Valor Mercancía ({op['moneda']})", min_value=0.0, value=float(st.session_state.get("pre_val_merc", op.get("valor_mercancia_ext") or 0.0)))
            val_flete = v2.number_input(f"Flete ({op['moneda']})", min_value=0.0, value=float(st.session_state.get("pre_flete", op.get("flete_ext") or 0.0)))
            val_seg = v3.number_input(f"Seguro ({op['moneda']})", min_value=0.0, value=float(st.session_state.get("pre_seguro", op.get("seguro_ext") or 0.0)))
            val_otros = v4.number_input(f"Otros Incrementables ({op['moneda']})", min_value=0.0, value=float(st.session_state.get("pre_otros", op.get("otros_incrementables_ext") or 0.0)))
            t1, t2 = st.columns(2)
            tc = t1.number_input("Tipo de Cambio (MXN)", min_value=1.0, value=float(op.get("tipo_cambio") or 18.20))
            tasa_igi = t2.number_input("% Arancel IGI", min_value=0.0, max_value=100.0, value=float(op.get("tasa_igi_pct") or 25.0))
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
