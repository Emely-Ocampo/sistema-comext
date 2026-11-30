import streamlit as st
import pandas as pd
from supabase import create_client, Client
from google import genai
from google.genai import types

st.set_page_config(page_title="Dashboard Logística y ComExt", page_icon="🚢", layout="wide")

# --- CONEXIONES A SUPABASE Y GEMINI IA ---
def get_supabase() -> Client:
    url = str(st.secrets["SUPABASE_URL"]).strip().strip('"').strip("'")
    key = str(st.secrets["SUPABASE_KEY"]).strip().strip('"').strip("'")
    return create_client(url, key)

def get_gemini():
    api_key = str(st.secrets["GEMINI_API_KEY"]).strip().strip('"').strip("'")
    return genai.Client(api_key=api_key)

supabase = get_supabase()

# Inicializar sesión
if "autenticado" not in st.session_state:
    st.session_state.autenticado = False
    st.session_state.usuario_actual = None

# --- PANTALLA DE INICIO DE SESIÓN ---
if not st.session_state.autenticado:
    col1, col2, col3 = st.columns([1, 1.5, 1])
    with col2:
        st.title("🚢 Sistema de Comercio Exterior")
        st.subheader("Acceso Restringido")
        with st.form("login_form"):
            user_input = st.text_input("Usuario").strip().lower()
            pass_input = st.text_input("Contraseña", type="password")
            submit = st.form_submit_button("Ingresar al Sistema", use_container_width=True)
            
            if submit:
                res = supabase.table("usuarios").select("*").eq("usuario", user_input).eq("password", pass_input).execute()
                if res.data and len(res.data) > 0:
                    user_db = res.data
                    if not user_db["activo"]:
                        st.error("🚫 Tu cuenta está suspendida. Contacta a la Administradora.")
                    else:
                        st.session_state.autenticado = True
                        st.session_state.usuario_actual = user_db
                        st.rerun()
                else:
                    st.error("❌ Usuario o contraseña incorrectos.")
    st.stop()

# --- PANEL PRINCIPAL ---
user = st.session_state.usuario_actual

with st.sidebar:
    st.title("🛃 Menú ComExt")
    st.write(f"👤 **{user['nombre']}**")
    st.caption(f"Nivel de acceso: **{user['rol']}**")
    st.divider()
    
    opcion = st.radio(
        "Selecciona un módulo:",
        [
            "📊 Tablero General",
            "🏢 Catálogo de Proveedores",
            "📦 Módulo 1: Pedido, Clasificación y Pre-Costeo",
            "📑 Módulo 2: Despacho y Auditoría",
            "💰 Módulo 3: Prorrateo y Costo Real",
            "🔐 Administración de Usuarios"
        ]
    )
    st.divider()
    if st.button("Cerrar Sesión", use_container_width=True):
        st.session_state.autenticado = False
        st.session_state.usuario_actual = None
        st.rerun()

# --- 1. TABLERO GENERAL ---
if opcion == "📊 Tablero General":
    st.title("📊 Dashboard de Operaciones de Importación")
    st.success("✅ Conectado en tiempo real a tu base de datos e Inteligencia Artificial.")
    
    provs = supabase.table("proveedores").select("id").execute()
    imps = supabase.table("importaciones").select("*").execute()
    
    col1, col2, col3 = st.columns(3)
    col1.metric("Proveedores Registrados", len(provs.data))
    col2.metric("Importaciones Activas", len(imps.data))
    aprobadas = len([i for i in imps.data if i.get("etiqueta_aprobada")])
    col3.metric("Con Etiqueta/Clasificación Aprobada", aprobadas)

    if imps.data:
        st.subheader("📋 Resumen de Órdenes de Importación")
        df_imp = pd.DataFrame(imps.data)
        cols = ["referencia", "regimen", "incoterm", "moneda", "estatus_modulo1", "etiqueta_aprobada", "impuestos_estimados_mxn"]
        st.dataframe(df_imp[cols], use_container_width=True, hide_index=True)

# --- 2. CATÁLOGO DE PROVEEDORES ---
elif opcion == "🏢 Catálogo de Proveedores":
    st.title("🏢 Catálogo de Proveedores Extranjeros")
    tab1, tab2 = st.tabs(["📋 Lista de Proveedores", "➕ Registrar Nuevo Proveedor"])
    
    with tab1:
        res = supabase.table("proveedores").select("*").order("id", desc=True).execute()
        if res.data:
            df = pd.DataFrame(res.data)
            columnas_ver = ["razon_social", "tax_id_vat", "pais", "direccion_completa", "banco_nombre", "cuenta_iban", "codigo_swift", "moneda_pago"]
            st.dataframe(df[columnas_ver], use_container_width=True, hide_index=True)
        else:
            st.info("Aún no tienes proveedores registrados.")

    with tab2:
        st.subheader("Alta de Proveedor Internacional")
        with st.form("form_proveedor", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            razon = c1.text_input("Nombre o Razón Social *")
            tax_id = c2.text_input("RFC / Tax ID / VAT *")
            pais = c3.text_input("País de Origen *")
            direccion = st.text_input("Dirección Completa (Calle, Ciudad, Estado, CP) *")
            
            st.markdown("##### 🏦 Datos Bancarios para Pagos Internacionales")
            b1, b2, b3, b4 = st.columns(4)
            banco = b1.text_input("Nombre del Banco *")
            cuenta = b2.text_input("Cuenta / IBAN *")
            swift = b3.text_input("Código SWIFT / BIC *")
            moneda = b4.selectbox("Moneda de Pago", ["USD", "EUR", "CNY", "MXN", "CAD"])
            
            if st.form_submit_button("💾 Guardar Proveedor en Base de Datos", use_container_width=True):
                if razon and tax_id and pais and direccion and banco and cuenta and swift:
                    supabase.table("proveedores").insert({
                        "razon_social": razon, "tax_id_vat": tax_id, "pais": pais,
                        "direccion_completa": direccion, "banco_nombre": banco,
                        "cuenta_iban": cuenta, "codigo_swift": swift, "moneda_pago": moneda,
                        "creado_por": user["usuario"]
                    }).execute()
                    st.success(f"✅ Proveedor '{razon}' guardado correctamente.")
                    st.rerun()
                else:
                    st.error("⚠️ Por favor llena todos los campos marcados con *.")

# --- 3. MÓDULO 1: PEDIDO, CLASIFICACIÓN IA, ETIQUETADO Y PRE-COSTEO ---
elif opcion == "📦 Módulo 1: Pedido, Clasificación y Pre-Costeo":
    st.title("📦 Módulo 1: Abastecimiento, Cumplimiento IA y Pre-Liquidación")
    
    provs_db = supabase.table("proveedores").select("id, razon_social, moneda_pago").execute()
    if not provs_db.data:
        st.warning("⚠️ Primero debes dar de alta al menos un proveedor en el 'Catálogo de Proveedores'.")
        st.stop()

    tab_nueva, tab_gestion = st.tabs(["➕ 1. Crear Pedido y Analizar Sales Confirmation", "🔍 2. Revisión de Etiqueta y Cálculo de Impuestos"])

    # PESTAÑA 1: CREAR PEDIDO + IA SALES CONFIRMATION
    with tab_nueva:
        st.subheader("Registro de Pedido Internacional y Clasificación Arancelaria IA")
        prov_map = {f"{p['razon_social']} ({p['moneda_pago']})": p for p in provs_db.data}
        
        c1, c2, c3, c4 = st.columns(4)
        ref_input = c1.text_input("Folio / Referencia del Pedido *", placeholder="Ej. IMP-2026-001").strip().upper()
        prov_sel = c2.selectbox("Proveedor Extranjero *", list(prov_map.keys()))
        regimen_sel = c3.selectbox("Régimen Aduanero", ["DEFINITIVA", "TEMPORAL"])
        incoterm_sel = c4.selectbox("Incoterm Pactado", ["EXW", "FOB", "FCA", "CIF", "CPT", "DDP"])
        
        desc_manual = st.text_area("Descripción adicional o uso del producto (opcional, ayuda a afinar la fracción arancelaria):")
        archivo_sc = st.file_uploader("📄 Sube la Sales Confirmation (PDF o Imagen JPG/PNG) *", type=["pdf", "png", "jpg", "jpeg"])

        if st.button("🤖 Analizar Sales Confirmation y Guardar Pedido", type="primary", use_container_width=True):
            if not ref_input or not archivo_sc:
                st.error("⚠️ Ingresa una Referencia y sube el archivo de la Sales Confirmation.")
            else:
                with st.spinner("🤖 La Inteligencia Artificial está leyendo tu Sales Confirmation y analizando fracciones TIGIE y NOMs..."):
                    try:
                        client = get_gemini()
                        file_bytes = archivo_sc.getvalue()
                        mime = archivo_sc.type
                        
                        prompt_sc = f"""
                        Eres un experto clasificador arancelario y especialista en Comercio Exterior en México (LIGIE / TIGIE, Ley Aduanera y NOMs).
                        Analiza esta Sales Confirmation. Información adicional del importador: {desc_manual}.
                        
                        Responde de forma estructurada y clara en español con estos 4 puntos:
                        1. **Resumen del Pedido:** Productos detectados, cantidades, valor total y moneda.
                        2. **Clasificación Arancelaria Sugerida (TIGIE 8 dígitos + NICO):** Indica la fracción sugerida, su descripción y el porcentaje aproximado de IGI (arancel general o preferencia T-MEC si aplica).
                        3. **Normas Oficiales Mexicanas (NOMs) de Etiquetado:** Indica qué NOM aplica (ej. NOM-050-SCFI, NOM-004-SE, NOM-024-SCFI, etc.) y enlista los **datos exactos obligatorios** que debe llevar la etiqueta comercial en español para pasar aduana sin multa.
                        4. **Permisos Previos / RRNA:** Indica si requiere algún padrón sectorial, permiso previo (COFEPRIS, SE, SEMARNAT) o certificado de origen.
                        """
                        
                        response = client.models.generate_content(
                            model="gemini-2.5-flash",
                            contents=[
                                types.Part.from_bytes(data=file_bytes, mime_type=mime),
                                prompt_sc
                            ]
                        )
                        resultado_ia = response.text
