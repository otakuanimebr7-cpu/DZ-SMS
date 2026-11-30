
import os
import logging
import requests

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

# ==========================================
# DZ SMS - SERVIDOR PRINCIPAL
# ==========================================

APP_NAME = "DZ SMS"
API_BASE = "https://hero-sms.com/api/v1"

API_KEY = os.getenv("HEROSMS_API_KEY")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("dz-sms")

app = FastAPI(
    title="DZ SMS API",
    description="Servidor oficial da plataforma DZ SMS",
    version="1.0.0"
)

# Permite comunicação com o site.
# Em produção, restringiremos aos domínios oficiais.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"]
)


# ==========================================
# CONEXÃO COM HERO SMS
# ==========================================

def hero_request(endpoint, params=None):
    if not API_KEY:
        raise HTTPException(
            status_code=503,
            detail="Chave da Hero SMS ainda não configurada."
        )

    headers = {
        "Authorization": f"ApiKey {API_KEY}",
        "Accept": "application/json"
    }

    try:
        response = requests.get(
            f"{API_BASE}{endpoint}",
            headers=headers,
            params=params,
            timeout=20
        )

        if response.status_code == 401:
            raise HTTPException(
                status_code=502,
                detail="Autenticação da Hero SMS recusada."
            )

        if response.status_code == 403:
            raise HTTPException(
                status_code=502,
                detail="Acesso não autorizado pela Hero SMS."
            )

        response.raise_for_status()
        return response.json()

    except HTTPException:
        raise

    except requests.RequestException:
        logger.exception("Erro na comunicação com Hero SMS")
        raise HTTPException(
            status_code=502,
            detail="Não foi possível consultar a Hero SMS."
        )

    except ValueError:
        raise HTTPException(
            status_code=502,
            detail="Resposta inválida recebida da Hero SMS."
        )


# ==========================================
# PÁGINA INICIAL DA API
# ==========================================

@app.get("/")
def inicio():
    return {
        "plataforma": APP_NAME,
        "status": "online",
        "versao": "1.0.0"
    }


# ==========================================
# VERIFICAR SERVIDOR
# ==========================================

@app.get("/api/status")
def status():
    return {
        "status": "online",
        "plataforma": APP_NAME,
        "integracao_configurada": bool(API_KEY)
    }


# ==========================================
# CONSULTAR OFERTAS DE SMS
# ==========================================

@app.get("/api/ofertas")
def ofertas(
    tipo: str = Query(default="sms", pattern="^(sms|call|voice)$"),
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

    dados = hero_request(
        f"/activations/offers/{tipo}",
        params=params
    )

    return {
        "plataforma": APP_NAME,
        "tipo": tipo,
        "ofertas": dados
    }


# ==========================================
# CONSULTAR ATIVAÇÕES ATIVAS
# ==========================================

@app.get("/api/ativacoes")
def ativacoes():
    dados = hero_request("/activations")

    return {
        "plataforma": APP_NAME,
        "ativacoes": dados
    }


# ==========================================
# CONSULTAR HISTÓRICO
# ==========================================

@app.get("/api/historico")
def historico(
    inicio: str = Query(..., description="Data ISO 8601 inicial"),
    fim: str = Query(..., description="Data ISO 8601 final")
):
    dados = hero_request(
        "/activations/history",
        params={
            "from": inicio,
            "to": fim
        }
    )

    return {
        "plataforma": APP_NAME,
        "historico": dados
    }


# ==========================================
# CONSULTAR ÚLTIMO SMS DE UMA ATIVAÇÃO
# ==========================================

@app.get("/api/ativacoes/{activation_id}/sms")
def consultar_sms(activation_id: str):
    if not activation_id.isdigit():
        raise HTTPException(
            status_code=400,
            detail="Identificador inválido."
        )

    dados = hero_request(
        f"/activations/{activation_id}/otp/last"
    )

    return {
        "sms": dados
    }


# ==========================================
# INICIALIZAÇÃO
# ==========================================

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "server:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8000"))
    )
