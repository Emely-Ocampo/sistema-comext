import streamlit as st
import pandas as pd
from datetime import datetime
from google.genai import types
from modulo1 import llamar_ia, preparar_archivo_para_ia

CLAVES_PEDIMENTO = [
    "A1 - Importación o Exportación Definitiva",
    "IN - Importación Temporal de Bienes para Transformación (IMMEX)",
    "AF - Importación Temporal de Activo Fijo (IMMEX)",
    "R1 - Rectificación de Pedimentos",
    "H1 - Retorno de Mercancías en el Mismo Estado",
    "F4 - Cambio de Régimen de Temporal a Definitiva (Insumos)",
    "F5 - Cambio de Régimen de Temporal a Definitiva (Activo Fijo)",
    "V1 - Transferencias Virtuales",
    "T1 - Importación y Exportación por Empresas de Mensajería",
    "OTRA - Especificar en observaciones"
]

CATEGORIAS_EXPEDIENTE = [
    ("1. Factura Comercial Final", True),
    ("2. Lista de Empaque (Packing List)", True),
    ("3. Documento de Transporte (BL / Guía Aérea / Carta Porte)", True),
    ("4. Pedimento Pagado / Simplificado", True),
    ("5. Acuse de Valor (COVE) y e-Documents", True),
    ("6. Manifestación de Valor y Hoja de Cálculo", True),
    ("7. Certificado de Origen (Tratado / Preferencial)", True),
    ("8. Póliza de Seguro Internacional", True),
    ("9. Factura(s) de Flete Internacional", True),
    ("10. Factura(s) de Gastos en Puerto / Maniobras / Demoras", True),
    ("11. Cuenta de Gastos del Agente Aduanal y Comprobante", True),
    ("12. Permisos Previos / Certificados NOM / RRNA (Según Dictamen M1)", True),
]

def mostrar_modulo2(supabase, user):
    st.title("📑 Módulo 2: Expediente Aduanal y Auditoría IA")
    ords_db = supabase.table("importaciones").select("*").order("id", desc=True).execute()
    if not ords_db.data:
        st.info("No hay operaciones registradas. Crea primero un pedido en el Módulo 1.")
        return

    ord_map = {f"{o['referencia']} — [{o['regimen']} | {o.get('clave_pedimento') or 'A1'}] — {o.get('estatus_modulo2') or 'PENDIENTE'}": o for o in ords_db.data}
    op = ord_map[st.selectbox("Selecciona la operación a integrar:", list(ord_map.keys()))]

    st.subheader("1️⃣ Datos del Pedimento y Clave Aduanal")
    c1, c2, c3 = st.columns([2, 1, 1])
    clave_actual = op.get("clave_pedimento") or "A1"
    idx_clave = next((i for i, c in enumerate(CLAVES_PEDIMENTO) if c.startswith(clave_actual)), 0)
    clave_sel = c1.selectbox("Clave de Pedimento (Anexo 22) *", CLAVES_PEDIMENTO, index=idx_clave)
    c2.text_input("Régimen (Módulo 1)", value=op["regimen"], disabled=True)
    if c3.button("💾 Guardar Clave", use_container_width=True):
        codigo_clave = clave_sel.split(" - ")[0].strip()
        supabase.table("importaciones").update({"clave_pedimento": codigo_clave}).eq("id", op["id"]).execute()
        st.success(f"✅ Clave {codigo_clave} guardada.")
        st.rerun()

    with st.expander("🤖 Ver Requerimientos de Permisos / NOMs detectados en Módulo 1", expanded=True):
        st.markdown(op.get("analisis_clasificacion_ia") or "Sin dictamen previo.")
    st.divider()
    st.subheader("2️⃣ Checklist Inteligente del Expediente (Múltiples archivos y opción N/A)")
    docs_db = supabase.table("expediente_documentos").select("*").eq("importacion_id", op["id"]).execute().data or []

    completados = 0
    for cat, _ in CATEGORIAS_EXPEDIENTE:
        regs_cat = [d for d in docs_db if d["categoria"] == cat]
        es_na = any(d.get("no_aplica") for d in regs_cat)
        archivos_cat = [d for d in regs_cat if not d.get("no_aplica") and d.get("nombre_archivo")]
        if es_na or len(archivos_cat) > 0:
            completados += 1

        with st.container(border=True):
            col_a, col_b, col_c = st.columns([2.5, 1, 2.5])
            estado_ico = "⚪ N/A" if es_na else ("✅ Cargado" if archivos_cat else "⏳ Pendiente")
            col_a.markdown(f"**{cat}**\n\nEstado: **{estado_ico}** ({len(archivos_cat)} archivo(s))")

            if es_na:
                if col_b.button("↩️ Reactivar", key=f"react_{cat}"):
                    supabase.table("expediente_documentos").delete().eq("importacion_id", op["id"]).eq("categoria", cat).eq("no_aplica", True).execute()
                    st.rerun()
            else:
                if col_b.button("🚫 No Aplica (N/A)", key=f"na_{cat}"):
                    supabase.table("expediente_documentos").insert({
                        "importacion_id": op["id"], "categoria": cat, "no_aplica": True, "subido_por": user["usuario"]
                    }).execute()
                    st.rerun()

                files_up = col_c.file_uploader(
                    "Subir uno o varios archivos", type=["pdf", "xlsx", "xls", "png", "jpg", "jpeg", "xml"],
                    accept_multiple_files=True, key=f"up_{cat}", label_visibility="collapsed"
                )
                if files_up and col_c.button(f"⬆️ Guardar ({len(files_up)})", key=f"btn_{cat}"):
                    for f in files_up:
                        import re
                        nombre_limpio = re.sub(r"[^a-zA-Z0-9._-]", "_", f.name)
                        ruta = f"{op['referencia']}/{datetime.now().strftime('%Y%m%d%H%M%S')}_{nombre_limpio}"
                        supabase.storage.from_("expedientes").upload(ruta, f.getvalue(), {"content-type": f.type or "application/octet-stream", "upsert": "true"})
                        supabase.table("expediente_documentos").insert({
                            "importacion_id": op["id"], "categoria": cat, "nombre_archivo": f.name,
                            "ruta_storage": ruta, "no_aplica": False, "subido_por": user["usuario"]
                        }).execute()
                    st.rerun()

            for doc in archivos_cat:
                d1, d2 = st.columns([4, 1])
                d1.caption(f"📎 {doc['nombre_archivo']} (subido por {doc.get('subido_por')})")
                if d2.button("🗑️", key=f"del_{doc['id']}"):
                    if doc.get("ruta_storage"):
                        supabase.storage.from_("expedientes").remove([doc["ruta_storage"]])
                    supabase.table("expediente_documentos").delete().eq("id", doc["id"]).execute()
                    st.rerun()

    progreso = completados / len(CATEGORIAS_EXPEDIENTE)
    st.progress(progreso, text=f"Avance de Integración del Expediente: {completados}/{len(CATEGORIAS_EXPEDIENTE)} rubros ({int(progreso*100)}%)")

    st.divider()
    st.subheader("3️⃣ Auditoría Integral IA y Cierre de Expediente")
    if st.button("🤖 Auditar Expediente y Cruzar Datos con IA", type="primary", use_container_width=True):
        with st.spinner("🤖 Auditando expediente completo contra dictamen del Módulo 1..."):
            resumen_docs = []
            for cat, _ in CATEGORIAS_EXPEDIENTE:
                regs = [d for d in docs_db if d["categoria"] == cat]
                if any(d.get("no_aplica") for d in regs):
                    resumen_docs.append(f"- {cat}: MARCADO COMO NO APLICA (N/A)")
                elif regs:
                    nombres = ", ".join(d["nombre_archivo"] for d in regs if d.get("nombre_archivo"))
                    resumen_docs.append(f"- {cat}: CARGADO ({nombres})")
                else:
                    resumen_docs.append(f"- {cat}: FALTANTE / PENDIENTE")

            prompt_aud = f"""Eres auditor senior de Comercio Exterior y glosa aduanal en México (Art. 36-A y 59 Ley Aduanera).
Revisa la operación {op['referencia']} | Régimen: {op['regimen']} | Clave de Pedimento: {op.get('clave_pedimento') or 'A1'} | Incoterm: {op['incoterm']}.

Dictamen previo del Módulo 1:
{op.get('analisis_clasificacion_ia') or 'Sin dictamen'}

Estado actual del expediente cargado:
{chr(10).join(resumen_docs)}

Evalúa en 3 puntos concretos:
1. Congruencia legal entre Régimen ({op['regimen']}) y Clave de Pedimento ({op.get('clave_pedimento') or 'A1'}).
2. Validación de permisos/NOMs obligatorios según el dictamen del Módulo 1 (alerta si marcaron N/A o falta algún permiso que sí era obligatorio).
3. Veredicto final: ¿El expediente está listo para glosa y cierre hacia prorrateo o qué falta subsanar?"""

            resp_aud = llamar_ia([prompt_aud])
            supabase.table("importaciones").update({
                "auditoria_expediente_ia": resp_aud.text,
                "estatus_modulo2": "AUDITADO POR IA"
            }).eq("id", op["id"]).execute()
            st.rerun()

    if op.get("auditoria_expediente_ia"):
        st.info(op["auditoria_expediente_ia"])

    if op.get("expediente_aprobado"):
        st.success("🔓 EXPEDIENTE CERRADO Y APROBADO: Habilitado para Módulo 3 (Prorrateo y Costo Real).")
    elif user["rol"] == "ADMIN":
        if st.button("✅ CERRAR EXPEDIENTE Y PASAR A MÓDULO 3", use_container_width=True):
            supabase.table("importaciones").update({
                "expediente_aprobado": True,
                "estatus_modulo2": "EXPEDIENTE CERRADO"
            }).eq("id", op["id"]).execute()
            st.rerun()
