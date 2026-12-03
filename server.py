
import os
import logging
import requests

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from urllib.parse import quote

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from supabase import create_client, Client

APP_NAME = "DZ SMS"
API_BASE = "https://5sim.net/v1"
API_KEY = os.getenv("SIM5_API_KEY")

# Configurações comerciais
USD_BRL_RATE = os.getenv("USD_BRL_RATE")
WHATSAPP_PRICE_BRL = Decimal("6.00")
PROFIT_MARGIN_BRL = Decimal("2.00")

# Supabase
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_SECRET_KEY = os.getenv("SUPABASE_SECRET_KEY")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("dz-sms")

supabase: Client | None = None

if SUPABASE_URL and SUPABASE_SECRET_KEY:
    try:
        supabase = create_client(
            SUPABASE_URL,
            SUPABASE_SECRET_KEY
        )
        logger.info("Cliente Supabase inicializado.")
    except Exception:
        logger.exception("Falha ao inicializar Supabase.")
else:
    logger.warning("Supabase ainda não configurado.")

app = FastAPI(
    title="DZ SMS API",
    description="Plataforma de revenda DZ SMS - integração 5SIM e Supabase",
    version="5.0.0"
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
    headers = {"Accept": "application/json"}

    if autenticado:
        if not API_KEY:
            raise HTTPException(
                status_code=503,
                detail="Chave da 5SIM não configurada."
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
            detail=f"A 5SIM retornou erro HTTP {status_code}."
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
# CONEXÃO COM SUPABASE
# =====================================

def obter_banco():
    if supabase is None:
        raise HTTPException(
            status_code=503,
            detail="Banco de dados não configurado."
        )

    return supabase


# =====================================
# CONFIGURAÇÃO DE PREÇOS
# =====================================

def obter_cotacao():
    if not USD_BRL_RATE:
        raise HTTPException(
            status_code=503,
            detail="Configure USD_BRL_RATE no Render."
        )

    try:
        cotacao = Decimal(
            USD_BRL_RATE.replace(",", ".")
        )

        if cotacao <= 0:
            raise ValueError()

        return cotacao

    except (InvalidOperation, ValueError):
        raise HTTPException(
            status_code=503,
            detail="A cotação USD_BRL_RATE está inválida."
        )


def calcular_preco(custo, caminho, cotacao):
    try:
        custo_decimal = Decimal(str(custo))

        if custo_decimal < 0:
            return None

        nome_caminho = " ".join(
            str(item).lower() for item in caminho
        )

        if "whatsapp" in nome_caminho:
            preco = WHATSAPP_PRICE_BRL
        else:
            preco = (
                custo_decimal * cotacao
                + PROFIT_MARGIN_BRL
            )

        return float(
            preco.quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP
            )
        )

    except (InvalidOperation, ValueError, TypeError):
        return None


def adicionar_precos(dados, cotacao, caminho=()):
    if isinstance(dados, dict):
        resultado = {}

        for chave, valor in dados.items():
            resultado[chave] = adicionar_precos(
                valor,
                cotacao,
                caminho + (chave,)
            )

        if "cost" in dados:
            preco = calcular_preco(
                dados["cost"],
                caminho,
                cotacao
            )

            if preco is not None:
                resultado["sale_price_brl"] = preco
                resultado["currency"] = "BRL"

        return resultado

    if isinstance(dados, list):
        return [
            adicionar_precos(item, cotacao, caminho)
            for item in dados
        ]

    return dados


# =====================================
# INÍCIO E STATUS
# =====================================

@app.get("/")
def inicio():
    return {
        "plataforma": APP_NAME,
        "fornecedor": "5SIM",
        "status": "online",
        "versao": "5.0.0"
    }


@app.get("/api/status")
def status():
    return {
        "plataforma": APP_NAME,
        "fornecedor": "5SIM",
        "status": "online",
        "integracao_configurada": bool(API_KEY),
        "banco_configurado": supabase is not None
    }


# =====================================
# TESTE DO BANCO DE DADOS
# =====================================

@app.get("/api/banco/status")
def banco_status():
    banco = obter_banco()

    try:
        banco.table("perfis").select(
            "id"
        ).limit(1).execute()

        return {
            "plataforma": APP_NAME,
            "banco": "conectado",
            "tabelas": "acessíveis"
        }

    except Exception:
        logger.exception("Falha ao consultar banco de dados.")

        raise HTTPException(
            status_code=503,
            detail="Não foi possível consultar as tabelas do banco."
        )


# =====================================
# CONFIGURAÇÃO COMERCIAL
# =====================================

@app.get("/api/config/precos")
def configuracao_precos():
    cotacao = obter_cotacao()

    return {
        "moeda": "BRL",
        "moeda_fornecedor": "USD",
        "cotacao_usd_brl": float(cotacao),
        "whatsapp_brl": float(WHATSAPP_PRICE_BRL),
        "margem_outros_servicos_brl": float(PROFIT_MARGIN_BRL)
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
# OFERTAS ORIGINAIS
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
# OFERTAS COM PREÇOS DE VENDA
# =====================================

@app.get("/api/ofertas-venda")
def ofertas_venda(
    pais: str = None,
    produto: str = None
):
    params = {}

    if pais:
        params["country"] = pais

    if produto:
        params["product"] = produto

    cotacao = obter_cotacao()

    dados = sim5_get(
        "/guest/prices",
        params=params
    )

    return adicionar_precos(dados, cotacao)


# =====================================
# PRODUTOS POR PAÍS E OPERADORA
# =====================================

@app.get("/api/produtos/{pais}/{operador}")
def produtos(pais: str, operador: str):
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

    return {
        "conectado": True,
        "fornecedor": "5SIM",
        "perfil": dados
    }


# =====================================
# CONSULTAR ATIVAÇÕES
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
