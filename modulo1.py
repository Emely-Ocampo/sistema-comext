import io
import pandas as pd
import streamlit as st
from datetime import datetime
from google import genai
from google.genai import types

def llamar_ia(contenido):
    api_key = str(st.secrets["GEMINI_API_KEY"]).strip().strip('"').strip("'")
    for version in ["v1beta", "v1"]:
        try:
            client = genai.Client(api_key=api_key, http_options={"api_version": version})
            modelos = [m.name for m in client.models.list() if "gemini" in m.name and "embedding" not in m.name and "imagen" not in m.name]
            preferidos = [m for m in modelos if "flash" in m] + modelos
            for mod in preferidos:
                try:
                    return client.models.generate_content(model=mod, contents=contenido)
                except Exception:
                    continue
        except Exception:
            continue
    raise RuntimeError("No se encontró un modelo activo en tu API Key. Revisa tu llave en Google AI Studio.")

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
        incoterm_sel = c4.selectbox("Incoterm", ["EXW", "FOB", "FCA", "CIF", "CPT", "DDP"])
        desc_manual = st.text_area("Descripción técnica, material o uso del producto (opcional pero recomendado):")
        archivo_sc = st.file_uploader(
            "📄 Sube Sales Confirmation (Excel, PDF o Imagen) *",
            type=["xlsx", "xls", "pdf", "png", "jpg", "jpeg"]
        )

        if st.button("🤖 Analizar Sales Confirmation y Guardar", type="primary", use_container_width=True):
            if not archivo_sc:
                st.error("⚠️ Sube la Sales Confirmation antes de continuar.")
            else:
                with st.spinner("🤖 Analizando partidas, fracciones TIGIE y agrupación por NOMs..."):
                    try:
                        folio_final = generar_folio_siguiente(supabase)
                        contenido_doc = preparar_archivo_para_ia(archivo_sc)
                        prompt_sc = f"""Eres especialista senior en Clasificación Arancelaria y Normas Oficiales Mexicanas (NOMs) para aduanas en México.
Analiza esta Sales Confirmation (Contexto adicional del usuario: {desc_manual or 'Ninguno'}).

Estructura tu dictamen obligatoriamente en estas 4 secciones claras:

### 1. 📋 Desglose Detallado por Partida / Producto
Presenta una tabla en Markdown con TODAS las partidas del documento incluyendo:
- No. Partida / SKU
- Descripción Comercial y Material
- Cantidad y Unidad
- Precio Unitario y Valor Total
- Fracción Arancelaria TIGIE (8 dígitos) + NICO (10 dígitos) sugerida
- % IGI (Arancel)
- NOM de Etiquetado aplicable
- RRNA / Permisos previos (si aplica)

### 2. 📦 Agrupación por Fracción Arancelaria (Para Pedimento)
Agrupa todos los productos/partidas que comparten exactamente la misma fracción arancelaria TIGIE. Para cada fracción indica:
- **Fracción TIGIE + NICO** y su descripción legal
- Lista de partidas/productos incluidos en esa fracción
- **Suma total de unidades/peso** y **Valor total agrupado** en moneda de factura
- % IGI y RRNA aplicables al grupo

### 3. 🏷️ Agrupación por Norma Oficial Mexicana (NOM) de Etiquetado
Agrupa los productos que se cubren con la misma NOM de información comercial/etiquetado (ej. NOM-004-SE, NOM-050-SCFI, NOM-024-SCFI, etc., o Exentos). Para cada grupo de NOM indica:
- **NOM aplicable**
- Lista de partidas/productos cubiertos por esta misma norma
- **Checklist exacto de datos obligatorios en español** que debe llevar la etiqueta para este grupo

### 4. ⚠️ Observaciones Críticas y Alertas Aduanales
Señala discrepancias, posibles RRNA (padrón sectorial, avisos automáticos, precios estimados) o recomendaciones antes del embarque."""

                        resp = llamar_ia([contenido_doc, prompt_sc])
                        prov_obj = prov_map[prov_sel]
                        supabase.table("importaciones").insert({
                            "referencia": folio_final, "proveedor_id": prov_obj["id"], "regimen": regimen_sel,
                            "incoterm": incoterm_sel, "moneda": prov_obj["moneda_pago"],
                            "productos_descripcion": desc_manual, "analisis_clasificacion_ia": resp.text,
                            "etiqueta_aprobada": False, "estatus_modulo1": "EN REVISIÓN DE ETIQUETA",
                            "creado_por": user["usuario"]
                        }).execute()
                        st.success(f"✅ Pedido **{folio_final}** analizado y guardado automáticamente.")
                        st.markdown(resp.text)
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
        archivo_etiq = st.file_uploader("Sube previo de etiqueta (Imagen o PDF)", type=["png", "jpg", "jpeg", "pdf"], key="etiq_up")
        if st.button("🤖 Revisar Etiqueta con IA", use_container_width=True) and archivo_etiq:
            with st.spinner("🤖 Auditando etiqueta..."):
                prompt_e = f"Audita esta etiqueta para aduana México según este dictamen: {op.get('analisis_clasificacion_ia')}. Indica si CUMPLE o TIENE OBSERVACIONES, revisa datos obligatorios (importador, RFC, origen, contenido, instrucciones) y qué corregir."
                resp_e = llamar_ia([types.Part.from_bytes(data=archivo_etiq.getvalue(), mime_type=archivo_etiq.type), prompt_e])
                supabase.table("importaciones").update({"revision_etiqueta_ia": resp_e.text}).eq("id", op["id"]).execute()
                st.rerun()

        if op.get("revision_etiqueta_ia"):
            st.info(op["revision_etiqueta_ia"])

        st.divider()
        if op.get("etiqueta_aprobada"):
            st.success("🔓 CANDADO LIBERADO: Etiqueta y Clasificación Aprobadas.")
        else:
            st.warning("🔒 CANDADO ACTIVO: La Administradora debe aprobar la etiqueta para habilitar el pre-costeo.")
            if user["rol"] == "ADMIN" and st.button("✅ APROBAR ETIQUETA Y CONTINUAR", type="primary"):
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
