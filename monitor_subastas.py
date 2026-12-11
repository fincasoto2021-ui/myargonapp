import os
import json
import hashlib
import requests
from datetime import datetime, timedelta
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
import firebase_admin
from firebase_admin import credentials, firestore

# ==============================================================================
# INICIALIZAR FIREBASE DE ARGON (argon-ab4fe)
# ==============================================================================
creds_json = os.environ.get("FIREBASE_CREDENTIALS_JSON", "").strip()
if creds_json:
    cred = credentials.Certificate(json.loads(creds_json))
    firebase_admin.initialize_app(cred)
else:
    firebase_admin.initialize_app()

db = firestore.client()

# ==============================================================================
# FILTROS DE CONSTRUCCIÓN, INGENIERÍA Y MITIGACIÓN (TODO PR & USVI)
# ==============================================================================
NAICS_OBJETIVO = ["236220", "562910", "238160", "238990", "237310", "238210", "238290", "238220"]

PALABRAS_INCLUIR = [
    "construction", "construcción", "construccion",
    "remodeling", "remodelación", "remodelacion",
    "renovation", "renovación", "renovacion", "rehabilitación", "rehabilitacion",
    "roof", "techo", "impermeabilización", "impermeabilizacion",
    "asbestos", "asbesto", "lead", "plomo",
    "mitigation", "mitigación", "mitigacion",
    "safe room", "refugio", "wind retrofit", "vientos",
    "ada", "elevator", "ascensor", "elevador",
    "fire alarm", "alarma de incendio", "hvac", "aire acondicionado", "chiller",
    "mejoras permanentes", "mejoras", "reparaciones", "reparación", "reparacion",
    "demolition", "demolición", "demolicion", "repavimentación", "asfalto",
    "eléctrico", "electrico", "subestación", "generador", "tubería", "plomería",
    "verja", "cancha", "puente", "alcantarilla", "escuela", "centro de gobierno"
]

PALABRAS_EXCLUIR = [
    "janitorial", "limpieza rutinaria", "security guard", "guardias de seguridad",
    "medical supplies", "suministros médicos", "software license", "sap enterprise",
    "catering", "alimentos", "cereal", "uniforms", "uniformes", "plan medico"
]

def generar_id(fuente: str, identificador: str) -> str:
    base = f"{fuente}-{identificador}".strip().lower()
    return hashlib.md5(base.encode("utf-8")).hexdigest()[:14].upper()

def es_relevante(texto: str, naics: str = "") -> bool:
    t = texto.lower()
    if any(ex in t for ex in PALABRAS_EXCLUIR):
        return False
    if naics in NAICS_OBJETIVO:
        return True
    return any(inc in t for inc in PALABRAS_INCLUIR)

def detectar_especialidad(texto: str) -> str:
    t = texto.lower()
    if any(k in t for k in ["asbesto", "asbestos", "plomo", "lead", "mitigación", "mitigation"]):
        return "Mitigación Ambiental"
    if any(k in t for k in ["techo", "roof", "impermeabilización", "impermeabilizacion"]):
        return "Techos"
    if any(k in t for k in ["eléctrico", "electrico", "subestación", "transformador", "generador", "alarma"]):
        return "Eléctrico / Alarmas"
    if any(k in t for k in ["hvac", "aire acondicionado", "chiller", "vfd"]):
        return "HVAC / Mecánico"
    if any(k in t for k in ["carretera", "asfalto", "repavimentación", "puente", "alcantarilla", "acceso peatonal"]):
        return "Infraestructura / Civil"
    return "Construcción General"

# ==============================================================================
# 1. ASG - REGISTRO ÚNICO DE SUBASTAS (asg.pr.gov/subastas)
# ==============================================================================
def buscar_asg_rus(browser) -> list:
    resultados = []
    page = browser.new_page()
    try:
        for num_pag in range(1, 4):
            url = f"https://asg.pr.gov/subastas?page={num_pag}"
            page.goto(url, wait_until="networkidle", timeout=60000)
            page.wait_for_timeout(3000)
            soup = BeautifulSoup(page.content(), "html.parser")

            for enlace in soup.find_all("a", href=True):
                href = enlace["href"]
                if "/subastas/" not in href:
                    continue
                contenedor = enlace.find_parent(["div", "article", "tr", "li"]) or enlace
                texto = contenedor.get_text(" | ", strip=True)
                if "Adjudicada" in texto or "Rechazo" in texto or "Cancelada" in texto:
                    continue
                if len(texto) > 25 and es_relevante(texto):
                    full_url = href if href.startswith("http") else f"https://asg.pr.gov{href}"
                    doc_id = generar_id("ASG-RUS", full_url)
                    resultados.append({
                        "docId": doc_id,
                        "codigo": f"ASG-{doc_id[:6]}",
                        "categoria": "Gobierno PR (ASG)",
                        "fuente": "ASG (asg.pr.gov)",
                        "titulo": texto[:250],
                        "agencia": "Agencia Gobierno PR",
                        "cierre": "Ver portal ASG",
                        "especialidad": detectar_especialidad(texto),
                        "link": full_url
                    })
    except Exception as e:
        print(f"[ASG RUS] Error: {
