import streamlit as st
import pandas as pd
from supabase import create_client, Client
from google import genai
from google.genai import types

st.set_page_config(page_title="Dashboard Logística y ComExt", page_icon="🚢", layout="wide")

def get_supabase() -> Client:
    url = str(st.secrets["SUPABASE_URL"]).strip().strip('"').strip("'")
    key = str(st.secrets["SUPABASE_KEY"]).strip().strip('"').strip("'")
    return create_client(url, key)

def get_gemini():
    api_key = str(st.secrets["GEMINI_API_KEY"]).strip().strip('"').strip("'")
    return genai.Client(api_key=api_key)

supabase = get_supabase()

if "autenticado" not in st.session_state:
    st.session_state.autenticado = False
    st.session_state.usuario_actual = None

# --- LOGIN ---
if not st.session_state.autenticado:
    col1, col2, col3 = st.columns([1, 1.5, 1])
    with col2:
        st.title("🚢 Sistema de Comercio Exterior")
        st.subheader("Acceso Restringido")
        with st.form("login_form"):
            user_input = st.text_input("Usuario").strip().lower()
            pass_input = st.text_input("Contraseña", type="password")
            if st.form_submit_button("Ingresar al Sistema", use_container_width=True):
                res = supabase.table("usuarios").select("*").eq("usuario", user_input).eq("password", pass_input).execute()
                if res.data and len(res.data) > 0:
                    user_db = res.data
                    if not user_db["activo"]:
                        st.error("🚫 Cuenta suspendida. Contacta a la Administradora.")
                    else:
                        st.session_state.autenticado = True
                        st.session_state.usuario_actual = user_db
                        st.rerun()
                else:
                    st.error("❌ Usuario o contraseña incorrectos.")
    st.stop()

user = st.session_state.usuario_actual

with st.sidebar:
    st.title("🛃 Menú ComExt")
    st.write(f"👤 **{user['nombre']}**")
    st.caption(f"Nivel: **{user['rol']}**")
    st.divider()
    opcion = st.radio("Módulos:", [
        "📊 Tablero General",
        "🏢 Catálogo de Proveedores",
        "📦 Módulo 1: Pedido, Clasificación y Pre-Costeo",
        "📑 Módulo 2: Despacho y Auditoría",
        "💰 Módulo 3: Prorrateo y Costo Real",
        "🔐 Administración de Usuarios"
    ])
    st.divider()
    if st.button("Cerrar Sesión", use_container_width=True):
        st.session_state.autenticado = False
        st.session_state.usuario_actual = None
        st.rerun()

# --- 1. TABLERO ---
if opcion == "📊 Tablero General":
    st.title("📊 Dashboard de Operaciones de Importación")
    provs = supabase.table("proveedores").select("id").execute()
    imps = supabase.table("importaciones").select("*").execute()
    c1, c2, c3 = st.columns(3)
    c1.metric("Proveedores Registrados", len(provs.data))
    c2.metric("Importaciones Activas", len(imps.data))
    c3.metric("Etiquetas Aprobadas", len([i for i in imps.data if i.get("etiqueta_aprobada")]))
    if imps.data:
        df_imp = pd.DataFrame(imps.data)
        st.dataframe(df_imp[["referencia", "regimen", "incoterm", "moneda", "estatus_modulo1", "etiqueta_aprobada", "impuestos_estimados_mxn"]], use_container_width=True, hide_index=True)

# --- 2. PROVEEDORES ---
elif opcion == "🏢 Catálogo de Proveedores":
    st.title("🏢 Catálogo de Proveedores Extranjeros")
    t1, t2 = st.tabs(["📋 Lista de Proveedores", "➕ Registrar Nuevo Proveedor"])
    with t1:
        res = supabase.table("proveedores").select("*").order("id", desc=True).execute()
        if res.data:
            cols = ["razon_social", "tax_id_vat", "pais", "direccion_completa", "banco_nombre", "cuenta_iban", "codigo_swift", "moneda_pago"]
            st.dataframe(pd.DataFrame(res.data)[cols], use_container_width=True, hide_index=True)
    with t2:
        with st.form("form_proveedor", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            razon = c1.text_input("Razón Social *")
            tax_id = c2.text_input("RFC / Tax ID / VAT *")
            pais = c3.text_input("País *")
            direccion = st.text_input("Dirección Completa *")
            b1, b2, b3, b4 = st.columns(4)
            banco = b1.text_input("Banco *")
            cuenta = b2.text_input("Cuenta / IBAN *")
            swift = b3.text_input("SWIFT / BIC *")
            moneda = b4.selectbox("Moneda", ["USD", "EUR", "CNY", "MXN", "CAD"])
            if st.form_submit_button("💾 Guardar Proveedor", use_container_width=True):
                if razon and tax_id and pais and direccion and banco and cuenta and swift:
                    supabase.table("proveedores").insert({
                        "razon_social": razon, "tax_id_vat": tax_id, "pais": pais,
                        "direccion_completa": direccion, "banco_nombre": banco,
                        "cuenta_iban": cuenta, "codigo_swift": swift, "moneda_pago": moneda,
                        "creado_por": user["usuario"]
                    }).execute()
                    st.success("✅ Proveedor guardado.")
                    st.rerun()
                else:
                    st.error("⚠️ Llena todos los campos con *.")

# --- 3. MÓDULO 1 ---
elif opcion == "📦 Módulo 1: Pedido, Clasificación y Pre-Costeo":
    st.title("📦 Módulo 1: Pedido, Clasificación IA y Pre-Costeo")
    provs_db = supabase.table("proveedores").select("id, razon_social, moneda_pago").execute()
    if not provs_db.data:
        st.warning("⚠️ Da de alta un proveedor primero.")
        st.stop()

    tab_nueva, tab_gestion = st.tabs(["➕ 1. Analizar Sales Confirmation", "🔍 2. Revisar Etiqueta e Impuestos"])

    with tab_nueva:
        prov_map = {f"{p['razon_social']} ({p['moneda_pago']})": p for p in provs_db.data}
        c1, c2, c3, c4 = st.columns(4)
        ref_input = c1.text_input("Folio Pedido *", placeholder="IMP-2026-001").strip().upper()
        prov_sel = c2.selectbox("Proveedor *", list(prov_map.keys()))
        regimen_sel = c3.selectbox("Régimen", ["DEFINITIVA", "TEMPORAL"])
        incoterm_sel = c4.selectbox("Incoterm", ["EXW", "FOB", "FCA", "CIF", "CPT", "DDP"])
        desc_manual = st.text_area("Descripción o uso del producto (opcional):")
        archivo_sc = st.file_uploader("📄 Sube Sales Confirmation (PDF o Imagen) *", type=["pdf", "png", "jpg", "jpeg"])

        if st.button("🤖 Analizar Sales Confirmation y Guardar", type="primary", use_container_width=True):
            if not ref_input or not archivo_sc:
                st.error("⚠️ Ingresa Folio y sube la Sales Confirmation.")
            else:
                with st.spinner("🤖 Analizando fracción TIGIE y NOMs..."):
                    try:
                        client = get_gemini()
                        prompt_sc = f"Eres clasificador arancelario en México. Analiza esta Sales Confirmation (Info extra: {desc_manual}). Indica: 1) Resumen de productos/valores, 2) Fracción arancelaria TIGIE sugerida y % IGI, 3) NOMs de etiquetado aplicables y datos obligatorios en español, 4) Permisos previos o RRNA."
                        resp = client.models.generate_content(
                            model="gemini-2.5-flash",
                            contents=[types.Part.from_bytes(data=archivo_sc.getvalue(), mime_type=archivo_sc.type), prompt_sc]
                        )
                        prov_obj = prov_map[prov_sel]
                        supabase.table("importaciones").insert({
                            "referencia": ref_input, "proveedor_id": prov_obj["id"], "regimen": regimen_sel,
                            "incoterm": incoterm_sel, "moneda": prov_obj["moneda_pago"],
                            "productos_descripcion": desc_manual, "analisis_clasificacion_ia": resp.text,
                            "etiqueta_aprobada": False, "estatus_modulo1": "EN REVISIÓN DE ETIQUETA",
                            "creado_por": user["usuario"]
                        }).execute()
                        st.success(f"✅ Pedido {ref_input} guardado.")
                        st.markdown(resp.text)
                    except Exception as e:
                        st.error(f"❌ Error: {e}")
with tab_gestion:
        ords_db = supabase.table("importaciones").select("*").order("id", desc=True).execute()
        if not ords_db.data:
            st.info("No hay pedidos registrados aún.")
        else:
            ord_map = {f"{o['referencia']} — [{o['estatus_modulo1']}]": o for o in ords_db.data}
            op = ord_map[st.selectbox("Selecciona operación:", list(ord_map.keys()))]
            with st.expander("📄 Ver Dictamen de Clasificación y NOMs"):
                st.markdown(op.get("analisis_clasificacion_ia") or "")

            st.subheader("🏷️ Paso A: Validación de Previo de Etiqueta")
            archivo_etiq = st.file_uploader("Sube previo de etiqueta (Imagen o PDF)", type=["png", "jpg", "jpeg", "pdf"], key="etiq_up")
            if st.button("🤖 Revisar Etiqueta con IA", use_container_width=True) and archivo_etiq:
                with st.spinner("🤖 Auditando etiqueta..."):
                    client = get_gemini()
                    prompt_e = f"Audita esta etiqueta para aduana México según este dictamen: {op.get('analisis_clasificacion_ia')}. Indica si CUMPLE o TIENE OBSERVACIONES, revisa datos obligatorios (importador, RFC, origen, contenido) y qué corregir."
                    resp_e = client.models.generate_content(
                        model="gemini-2.5-flash",
                        contents=[types.Part.from_bytes(data=archivo_etiq.getvalue(), mime_type=archivo_etiq.type), prompt_e]
                    )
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
                c1.file_uploader("1. Factura Comercial", type=["pdf", "png", "jpg"], key="f1")
                c2.file_uploader("2. Packing List", type=["pdf", "png", "jpg"], key="f2")
                c3.file_uploader("3. Factura de Flete", type=["pdf", "png", "jpg"], key="f3")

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
                        st.success(f"### 💵 Monto Estimado a Pagar en Aduana: ${total:,.2f} MXN")
                        m1, m2, m3, m4, m5 = st.columns(5)
                        m1.metric("Valor Aduana", f"${va_mxn:,.2f}")
                        m2.metric("IGI", f"${igi:,.2f}")
                        m3.metric("DTA", f"${dta:,.2f}")
                        m4.metric("PRV", f"${prv:,.2f}")
                        m5.metric("IVA", f"${iva:,.2f}")

# --- 4. MÓDULO 2 ---
elif opcion == "📑 Módulo 2: Despacho y Auditoría":
    st.title("📑 Módulo 2: Expediente Aduanal y Auditoría")
    st.info("🚧 Siguiente fase: Carga de Pedimento, COVE, BL y auditoría de faltantes.")

# --- 5. MÓDULO 3 ---
elif opcion == "💰 Módulo 3: Prorrateo y Costo Real":
    st.title("💰 Módulo 3: Prorrateo Automático (Landed Cost)")
    if user["rol"] != "ADMIN":
        st.error("🔒 Candado exclusivo para Administradora.")
    else:
        st.info("🚧 Fase final: Cálculo automático de costo real por SKU.")

# --- 6. USUARIOS ---
elif opcion == "🔐 Administración de Usuarios":
    st.title("🔐 Control de Usuarios y Permisos")
    if user["rol"] != "ADMIN":
        st.error("🔒 Solo la Administradora puede gestionar usuarios.")
    else:
        col_izq, col_der = st.columns([1, 1.5])
        with col_izq:
            with st.form("nuevo_usuario", clear_on_submit=True):
                n_nombre = st.text_input("Nombre completo")
                n_user = st.text_input("Usuario").strip().lower()
                n_pass = st.text_input("Contraseña", type="password")
                n_rol = st.selectbox("Rol", ["OPERATIVO", "ADMIN"])
                if st.form_submit_button("Crear Usuario", use_container_width=True) and n_nombre and n_user and n_pass:
                    try:
                        supabase.table("usuarios").insert({"usuario": n_user, "password": n_pass, "nombre": n_nombre, "rol": n_rol, "activo": True}).execute()
                        st.success(f"✅ Usuario '{n_user}' creado.")
                        st.rerun()
                    except Exception:
                        st.error("⚠️ Usuario ya existe.")
        with col_der:
            u_db = supabase.table("usuarios").select("id, usuario, nombre, rol, activo").order("id").execute()
            if u_db.data:
                st.dataframe(pd.DataFrame(u_db.data), use_container_width=True, hide_index=True)
                u_sel = st.selectbox("Usuario:", [u["usuario"] for u in u_db.data if u["usuario"] != "emely"])
                if u_sel:
                    b1, b2 = st.columns(2)
                    if b1.button("🚫 Suspender"):
                        supabase.table("usuarios").update({"activo": False}).eq("usuario", u_sel).execute()
                        st.rerun()
                    if b2.button("✅ Reactivar"):
                        supabase.table("usuarios").update({"activo": True}).eq("usuario", u_sel).execute()
                        st.rerun()                        
