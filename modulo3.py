import streamlit as st
import pandas as pd
import io
import json
import re
from modulo1 import llamar_ia


def mostrar_modulo3(supabase, user):
    st.title("💰 Módulo 3: Prorrateo Automático (Landed Cost)")
    if user["rol"] != "ADMIN":
        st.error("🔒 Candado exclusivo para Administradora.")
        return

    ops = supabase.table("importaciones").select("*").order("id", desc=True).execute().data or []
    if not ops:
        st.warning("No hay operaciones registradas todavía.")
        return

    opciones = {f"{o['referencia']} | {o.get('proveedor_nombre', 'Sin proveedor')} ({o.get('estatus', '')})": o for o in ops}
    sel = st.selectbox("Selecciona la Operación a Prorratear:", list(opciones.keys()))
    op = opciones[sel]

    st.divider()
    st.subheader("📦 1. Partidas de la Factura Comercial (SKUs y Cantidades)")

    if "partidas_m3" not in st.session_state or st.session_state.get("op_m3_id") != op["id"]:
        st.session_state["op_m3_id"] = op["id"]
        st.session_state["partidas_m3"] = pd.DataFrame([
            {"SKU": "70825-40002", "Descripcion": "Kit de Maquillaje Vampire", "Cantidad": 100, "Precio_Unit_USD": 1.50}
        ])

    c_b1, c_b2 = st.columns([1.2, 1.8])
    if c_b1.button("🤖 Extraer SKUs desde Factura del Módulo 2", use_container_width=True):
        docs_m2 = (
            supabase.table("expediente_documentos")
            .select("*")
            .eq("importacion_id", op["id"])
            .ilike("categoria", "%1. Factura comercial%")
            .execute()
            .data
            or []
        )
        if not docs_m2:
            st.warning("No se encontró una Factura Comercial guardada en el Módulo 2 para esta operación. Puedes subirla aquí a la derecha.")
        else:
            with st.spinner("Leyendo partidas de la Factura Comercial del expediente..."):
                try:
                    doc_f = docs_m2[-1]
                    contenido = supabase.storage.from_("expedientes").download(doc_f["ruta_storage"])
                    hojas = pd.read_excel(io.BytesIO(contenido), sheet_name=None)
                    txt_fac = "\n".join(
                        f"--- {h} ---\n{df.dropna(how='all').dropna(axis=1, how='all').fillna('').to_string(index=False)}"
                        for h, df in hojas.items()
                    )
                    prompt_p = f"""Extrae TODAS las partidas de productos de esta factura comercial (ignora filas de totales, anticipos, descuentos globales o cargos LCL).
Factura:
{txt_fac[:9500]}

Responde ÚNICAMENTE un arreglo JSON válido con objetos con estas claves exactas:
[
  {{"SKU": "código o modelo", "Descripcion": "nombre del producto", "Cantidad": 0, "Precio_Unit_USD": 0.0}}
]"""
                    r_p = llamar_ia([prompt_p])
                    b_p = re.sub(r"<think>.*?</think>", "", r_p.text, flags=re.DOTALL).strip()
                    lista_p = json.loads(b_p[b_p.find("["):b_p.rfind("]") + 1])
                    if lista_p:
                        st.session_state["partidas_m3"] = pd.DataFrame(lista_p)
                        st.success(f"✅ Se extrajeron {len(lista_p)} partidas desde {doc_f['nombre_archivo']}.")
                except Exception as e_p:
                    st.error(f"No se pudieron extraer automáticamente las partidas: {e_p}")

    up_fac_m3 = c_b2.file_uploader("O sube aquí la Factura en Excel (.xls / .xlsx) para cargar partidas", type=["xls", "xlsx"], label_visibility="collapsed")
    if up_fac_m3 and st.button("📥 Cargar Excel subido", use_container_width=True):
        with st.spinner("Extrayendo partidas del Excel..."):
            try:
                hojas = pd.read_excel(up_fac_m3, sheet_name=None)
                txt_fac = "\n".join(
                    f"--- {h} ---\n{df.dropna(how='all').dropna(axis=1, how='all').fillna('').to_string(index=False)}"
                    for h, df in hojas.items()
                )
                prompt_p = f"""Extrae TODAS las partidas de productos de esta factura comercial (ignora filas de totales, anticipos, descuentos globales o cargos LCL).
Factura:
{txt_fac[:9500]}

Responde ÚNICAMENTE un arreglo JSON válido con objetos con estas claves exactas:
[
  {{"SKU": "código o modelo", "Descripcion": "nombre del producto", "Cantidad": 0, "Precio_Unit_USD": 0.0}}
]"""
                r_p = llamar_ia([prompt_p])
                b_p = re.sub(r"<think>.*?</think>", "", r_p.text, flags=re.DOTALL).strip()
                lista_p = json.loads(b_p[b_p.find("["):b_p.rfind("]") + 1])
                if lista_p:
                    st.session_state["partidas_m3"] = pd.DataFrame(lista_p)
                    st.success(f"✅ Se cargaron {len(lista_p)} partidas correctamente.")
            except Exception as e_u:
                st.error(f"Error al procesar el Excel: {e_u}")

    df_edit = st.data_editor(
        st.session_state["partidas_m3"],
        num_rows="dynamic",
        use_container_width=True,
        key="editor_partidas_m3",
    )

    st.divider()
    st.subheader("🧾 2. Impuestos Pagados en Pedimento y Gastos Reales de Importación (MXN)")

    tc_default = float(op.get("tipo_cambio") or 18.5000)
    igi_default = float(op.get("igi_mxn") or 0.0)
    dta_default = float(op.get("dta_mxn") or 0.0)
    prv_default = float(op.get("prv_mxn") or 290.0)
    iva_default = float(op.get("iva_mxn") or 0.0)

    g1, g2, g3, g4, g5 = st.columns(5)
    tc_real = g1.number_input("Tipo de Cambio Pedimento (MXN)", min_value=1.0, value=tc_default, step=0.0001, format="%.4f")
    igi_real = g2.number_input("IGI Pagado (MXN)", min_value=0.0, value=igi_default, step=10.0)
    dta_real = g3.number_input("DTA Pagado (MXN)", min_value=0.0, value=dta_default, step=10.0)
    prv_real = g4.number_input("PRV / Prevalidación (MXN)", min_value=0.0, value=prv_default, step=10.0)
    iva_prv_real = g5.number_input("IVA Prevalidación (MXN)", min_value=0.0, value=round(prv_default * 0.16, 2), step=1.0)

    g6, g7, g8, g9, g10 = st.columns(5)
    iva_ped_real = g6.number_input("IVA Pedimento (MXN)", min_value=0.0, value=iva_default, step=10.0)
    flete_mxn = g7.number_input("Flete Internacional + LCL (MXN)", min_value=0.0, value=0.0, step=100.0)
    maniobras_mxn = g8.number_input("Maniobras / Puerto / Almacenaje (MXN)", min_value=0.0, value=0.0, step=100.0)
    honorarios_mxn = g9.number_input("Cuenta Gastos Agente Aduanal (MXN)", min_value=0.0, value=0.0, step=100.0)
    flete_nac_mxn = g10.number_input("Transporte Nacional y Otros (MXN)", min_value=0.0, value=0.0, step=100.0)

    if st.button("🧮 Calcular Prorrateo y Costo Real Aterrizado por SKU", type="primary", use_container_width=True):
        df_calc = df_edit.copy()
        df_calc["Cantidad"] = pd.to_numeric(df_calc["Cantidad"], errors="coerce").fillna(0)
        df_calc["Precio_Unit_USD"] = pd.to_numeric(df_calc["Precio_Unit_USD"], errors="coerce").fillna(0.0)
        df_calc = df_calc[df_calc["Cantidad"] > 0].copy()

        if df_calc.empty:
            st.error("Agrega al menos una partida con Cantidad mayor a 0.")
            return

        df_calc["Total_FOB_USD"] = df_calc["Cantidad"] * df_calc["Precio_Unit_USD"]
        df_calc["Total_FOB_MXN"] = df_calc["Total_FOB_USD"] * tc_real
        suma_fob_mxn = df_calc["Total_FOB_MXN"].sum()

        if suma_fob_mxn <= 0:
            st.error("El valor total de las partidas debe ser mayor a 0.")
            return

        total_gastos_mxn = (
            igi_real + dta_real + prv_real + iva_prv_real + iva_ped_real
            + flete_mxn + maniobras_mxn + honorarios_mxn + flete_nac_mxn
        )
        df_calc["Participacion_%"] = (df_calc["Total_FOB_MXN"] / suma_fob_mxn) * 100
        df_calc["Gastos_Prorrateados_MXN"] = (df_calc["Total_FOB_MXN"] / suma_fob_mxn) * total_gastos_mxn
        df_calc["Costo_Total_Aterrizado_MXN"] = df_calc["Total_FOB_MXN"] + df_calc["Gastos_Prorrateados_MXN"]
        df_calc["Costo_Unit_Real_MXN"] = df_calc["Costo_Total_Aterrizado_MXN"] / df_calc["Cantidad"]
        df_calc["Factor_Importacion"] = df_calc["Costo_Total_Aterrizado_MXN"] / df_calc["Total_FOB_MXN"]

        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Valor Mercancía (MXN)", f"${suma_fob_mxn:,.2f}")
        k2.metric("Impuestos + Gastos (MXN)", f"${total_gastos_mxn:,.2f}")
        k3.metric("Costo Total Lote (MXN)", f"${(suma_fob_mxn + total_gastos_mxn):,.2f}")
        k4.metric("Factor Promedio", f"{((suma_fob_mxn + total_gastos_mxn) / suma_fob_mxn):.4f}x")

        st.dataframe(
            df_calc.style.format({
                "Cantidad": "{:,.0f}",
                "Precio_Unit_USD": "${:,.4f}",
                "Total_FOB_USD": "${:,.2f}",
                "Total_FOB_MXN": "${:,.2f}",
                "Participacion_%": "{:.2f}%",
                "Gastos_Prorrateados_MXN": "${:,.2f}",
                "Costo_Total_Aterrizado_MXN": "${:,.2f}",
                "Costo_Unit_Real_MXN": "${:,.4f}",
                "Factor_Importacion": "{:.4f}x",
            }),
            use_container_width=True,
        )

        buf_xl = io.BytesIO()
        with pd.ExcelWriter(buf_xl, engine="openpyxl") as writer:
            df_calc.to_excel(writer, index=False, sheet_name="Prorrateo_Landed_Cost")
        st.download_button(
            "📥 Descargar Matriz de Prorrateo en Excel (.xlsx)",
            data=buf_xl.getvalue(),
            file_name=f"Prorrateo_{op['referencia']}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )
