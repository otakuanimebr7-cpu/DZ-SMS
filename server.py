
import os
import logging
import requests

from urllib.parse import quote
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

APP_NAME = "DZ SMS"
API_BASE = "https://5sim.net/v1"
API_KEY = os.getenv("SIM5_API_KEY")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("dz-sms")

app = FastAPI(
    title="DZ SMS API",
    description="Plataforma de revenda DZ SMS - integração 5SIM",
    version="3.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"]
)


# =====================================
# CONEXÃO COM 5SIM
# =====================================

def sim5_get(endpoint, params=None, autenticado=False):

    headers = {
        "Accept": "application/json"
    }

    if autenticado:
        if not API_KEY:
            raise HTTPException(
                status_code=503,
                detail="Chave da 5SIM não configurada no servidor."
            )

        headers["Authorization"] = f"Bearer {API_KEY}"

    try:
        response = requests.get(
            API_BASE + endpoint,
            headers=headers,
            params=params,
            timeout=30
        )

        response.raise_for_status()
        return response.json()

    except requests.HTTPError as erro:
        status_code = erro.response.status_code

        logger.error(
            "Erro HTTP na 5SIM: %s - %s",
            endpoint,
            status_code
        )

        raise HTTPException(
            status_code=502,
            detail=f"A 5SIM retornou um erro HTTP {status_code}."
        )

    except requests.RequestException:
        logger.exception("Erro de conexão com a 5SIM.")

        raise HTTPException(
            status_code=502,
            detail="Não foi possível conectar à 5SIM."
        )

    except ValueError:
        raise HTTPException(
            status_code=502,
            detail="A 5SIM retornou uma resposta inválida."
        )


# =====================================
# INÍCIO E STATUS
# =====================================

@app.get("/")
def inicio():
    return {
        "plataforma": APP_NAME,
        "fornecedor": "5SIM",
        "status": "online",
        "versao": "3.0.0"
    }


@app.get("/api/status")
def status():
    return {
        "plataforma": APP_NAME,
        "fornecedor": "5SIM",
        "status": "online",
        "integracao_configurada": bool(API_KEY)
    }


# =====================================
# LISTA DE PAÍSES
# =====================================

@app.get("/api/paises")
def paises():
    return sim5_get("/guest/countries")


# =====================================
# CATÁLOGO AUTOMÁTICO
# =====================================

@app.get("/api/catalogo")
def catalogo(
    pais: str = None,
    produto: str = None
):
    params = {}

    if pais:
        params["country"] = pais

    if produto:
        params["product"] = produto

    dados_paises = paises()

    dados_precos = sim5_get(
        "/guest/prices",
        params=params
    )

    return {
        "plataforma": APP_NAME,
        "fornecedor": "5SIM",
        "paises": dados_paises,
        "ofertas": dados_precos
    }


# =====================================
# CONSULTAR PREÇOS E OFERTAS
# =====================================

@app.get("/api/ofertas")
def ofertas(
    pais: str = None,
    produto: str = None
):
    params = {}

    if pais:
        params["country"] = pais

    if produto:
        params["product"] = produto

    return sim5_get(
        "/guest/prices",
        params=params
    )


# =====================================
# PRODUTOS POR PAÍS E OPERADORA
# =====================================

@app.get("/api/produtos/{pais}/{operador}")
def produtos(
    pais: str,
    operador: str
):
    pais_url = quote(pais, safe="")
    operador_url = quote(operador, safe="")

    return sim5_get(
        f"/guest/products/{pais_url}/{operador_url}"
    )


# =====================================
# PERFIL DA CONTA 5SIM
# =====================================

@app.get("/api/conta/status")
def conta_status():
    dados = sim5_get(
        "/user/profile",
        autenticado=True
    )

    # Não retorna dados pessoais desnecessários.
    return {
        "conectado": True,
        "fornecedor": "5SIM",
        "perfil": dados
    }


# =====================================
# CONSULTAR ATIVAÇÕES DA CONTA
# =====================================

@app.get("/api/ativacoes/{activation_id}")
def consultar_ativacao(activation_id: str):

    if not activation_id.isdigit():
        raise HTTPException(
            status_code=400,
            detail="Identificador inválido."
        )

    return sim5_get(
        f"/user/check/{activation_id}",
        autenticado=True
    )
