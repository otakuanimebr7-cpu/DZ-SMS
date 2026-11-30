
import os
import logging
import requests

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

APP_NAME = "DZ SMS"
API_BASE = "https://hero-sms.com/api/v1"
API_KEY = os.getenv("HEROSMS_API_KEY")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("dz-sms")

app = FastAPI(
    title="DZ SMS API",
    description="Plataforma de revenda DZ SMS",
    version="2.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"]
)


# =====================================
# CONEXÃO COM HERO SMS
# =====================================

def hero_get(endpoint, params=None):
    if not API_KEY:
        raise HTTPException(
            status_code=503,
            detail="Chave Hero SMS não configurada."
        )

    headers = {
        "Authorization": f"ApiKey {API_KEY}",
        "Accept": "application/json"
    }

    try:
        response = requests.get(
            API_BASE + endpoint,
            headers=headers,
            params=params,
            timeout=30
        )

        response.raise_for_status()
        return response.json()

    except requests.RequestException:
        logger.exception("Erro na consulta Hero SMS: %s", endpoint)
        raise HTTPException(
            status_code=502,
            detail="Erro ao consultar a Hero SMS."
        )

    except ValueError:
        raise HTTPException(
            status_code=502,
            detail="Resposta inválida da Hero SMS."
        )


# =====================================
# INÍCIO E STATUS
# =====================================

@app.get("/")
def inicio():
    return {
        "plataforma": APP_NAME,
        "status": "online",
        "versao": "2.0.0"
    }


@app.get("/api/status")
def status():
    return {
        "plataforma": APP_NAME,
        "status": "online",
        "integracao_configurada": bool(API_KEY)
    }


# =====================================
# CATÁLOGO AUTOMÁTICO
# =====================================

@app.get("/api/catalogo")
def catalogo():
    if not API_KEY:
        raise HTTPException(
            status_code=503,
            detail="Configure a chave da Hero SMS."
        )

    catalogo = {
        "plataforma": APP_NAME,
        "categorias": {},
        "erros": []
    }

    # Ofertas de ativações por SMS, ligação e voz
    for tipo in ["sms", "call", "voice"]:
        try:
            dados = hero_get(
                f"/activations/offers/{tipo}"
            )

            catalogo["categorias"][tipo] = {
                "disponivel": True,
                "dados": dados
            }

        except HTTPException:
            catalogo["categorias"][tipo] = {
                "disponivel": False,
                "dados": None
            }

            catalogo["erros"].append(
                f"Não foi possível consultar ofertas de {tipo}."
            )

    # Ofertas de e-mail
    try:
        dados_email = hero_get("/emails/offers")

        catalogo["categorias"]["emails"] = {
            "disponivel": True,
            "dados": dados_email
        }

    except HTTPException:
        catalogo["categorias"]["emails"] = {
            "disponivel": False,
            "dados": None
        }

        catalogo["erros"].append(
            "Não foi possível consultar ofertas de e-mail."
        )

    return catalogo


# =====================================
# CONSULTAR OFERTAS DE ATIVAÇÃO
# =====================================

@app.get("/api/ofertas")
def ofertas(
    tipo: str = Query(
        default="sms",
        pattern="^(sms|call|voice)$"
    ),
    servico: str = None,
    pais: str = None,
    operador: str = None
):
    params = {}

    if servico:
        params["services"] = servico

    if pais:
        params["countries"] = pais

    if operador:
        params["operators"] = operador

    return hero_get(
        f"/activations/offers/{tipo}",
        params=params
    )


# =====================================
# DOMÍNIOS DE E-MAIL
# =====================================

@app.get("/api/emails/dominios")
def dominios_email():
    return hero_get("/emails/domains")


# =====================================
# ATIVAÇÕES ATIVAS
# =====================================

@app.get("/api/ativacoes")
def ativacoes():
    return hero_get("/activations")


# =====================================
# HISTÓRICO DE ATIVAÇÕES
# =====================================

@app.get("/api/historico")
def historico(
    inicio: str,
    fim: str
):
    return hero_get(
        "/activations/history",
        params={
            "from": inicio,
            "to": fim
        }
    )


# =====================================
# ÚLTIMO SMS RECEBIDO
# =====================================

@app.get("/api/ativacoes/{activation_id}/sms")
def consultar_sms(activation_id: str):
    if not activation_id.isdigit():
        raise HTTPException(
            status_code=400,
            detail="Identificador inválido."
        )

    return hero_get(
        f"/activations/{activation_id}/otp/last"
    )


# =====================================
# ESTATÍSTICAS
# =====================================

@app.get("/api/estatisticas")
def estatisticas():
    return hero_get("/activations/stats")


# =====================================
# OFERTAS DE DURAÇÃO PERSONALIZADA
# =====================================

@app.get("/api/duracoes")
def duracoes():
    return hero_get(
        "/classifiers/activations/custom-durations"
    )
