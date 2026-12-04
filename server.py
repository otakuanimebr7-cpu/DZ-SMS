import os
import logging
import requests

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from urllib.parse import quote

from fastapi import (
    FastAPI,
    HTTPException,
    Depends
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import (
    HTTPBearer,
    HTTPAuthorizationCredentials
)
from supabase import create_client, Client


# =====================================
# CONFIGURAÇÕES
# =====================================

APP_NAME = "DZ SMS"
API_BASE = "https://5sim.net/v1"
API_KEY = os.getenv("SIM5_API_KEY")

USD_BRL_RATE = os.getenv("USD_BRL_RATE")
WHATSAPP_PRICE_BRL = Decimal("6.00")
PROFIT_MARGIN_BRL = Decimal("2.00")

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
        logger.info("Supabase inicializado.")
    except Exception:
        logger.exception("Falha ao inicializar Supabase.")
else:
    logger.warning("Supabase não configurado.")


# =====================================
# APLICAÇÃO
# =====================================

app = FastAPI(
    title="DZ SMS API",
    description="Plataforma DZ SMS - 5SIM, Supabase e Carteira",
    version="7.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"]
)

bearer_scheme = HTTPBearer(auto_error=False)


# =====================================
# BANCO DE DADOS
# =====================================

def obter_banco():
    if supabase is None:
        raise HTTPException(
            status_code=503,
            detail="Banco de dados não configurado."
        )

    return supabase


# =====================================
# AUTENTICAÇÃO DOS CLIENTES
# =====================================

def obter_usuario(
    credentials: HTTPAuthorizationCredentials = Depends(
        bearer_scheme
    )
):
    banco = obter_banco()

    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Faça login para acessar esta área."
        )

    token = credentials.credentials

    try:
        resposta = banco.auth.get_user(token)
        usuario = resposta.user

        if not usuario or not usuario.id:
            raise HTTPException(
                status_code=401,
                detail="Sessão inválida ou expirada."
            )

        return usuario

    except HTTPException:
        raise

    except Exception:
        logger.warning(
            "Falha na autenticação de um cliente."
        )

        raise HTTPException(
            status_code=401,
            detail="Sessão inválida ou expirada."
        )


# =====================================
# CONEXÃO COM 5SIM
# =====================================

def sim5_get(
    endpoint,
    params=None,
    autenticado=False
):
    headers = {
        "Accept": "application/json"
    }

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
        logger.exception(
            "Erro de conexão com a 5SIM."
        )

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
# PREÇOS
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
            str(item).lower()
            for item in caminho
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

    except (
        InvalidOperation,
        ValueError,
        TypeError
    ):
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
            adicionar_precos(
                item,
                cotacao,
                caminho
            )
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
        "versao": "7.0.0"
    }


@app.get("/api/status")
def status():
    return {
        "plataforma": APP_NAME,
        "fornecedor": "5SIM",
        "status": "online",
        "versao": "7.0.0",
        "integracao_configurada": bool(API_KEY),
        "banco_configurado": supabase is not None,
        "autenticacao": "supabase",
        "carteira": "integrada"
    }


# =====================================
# TESTE DO BANCO
# =====================================

@app.get("/api/banco/status")
def banco_status():
    banco = obter_banco()

    try:
        banco.table("perfis").select(
            "id"
        ).limit(1).execute()

        banco.table("pedidos").select(
            "id"
        ).limit(1).execute()

        banco.table("carteiras").select(
            "user_id"
        ).limit(1).execute()

        banco.table("carteira_transacoes").select(
            "id"
        ).limit(1).execute()

        return {
            "plataforma": APP_NAME,
            "banco": "conectado",
            "tabelas": "acessíveis",
            "carteira": "acessível",
            "transacoes": "acessíveis"
        }

    except Exception:
        logger.exception(
            "Falha ao consultar tabelas."
        )

        raise HTTPException(
            status_code=503,
            detail="Não foi possível consultar todas as tabelas."
        )


# =====================================
# PERFIL DO CLIENTE
# =====================================

@app.get("/api/cliente/perfil")
def cliente_perfil(
    usuario=Depends(obter_usuario)
):
    banco = obter_banco()

    try:
        resultado = (
            banco.table("perfis")
            .select("id,nome,criado_em")
            .eq("id", usuario.id)
            .limit(1)
            .execute()
        )

        perfil = (
            resultado.data[0]
            if resultado.data
            else None
        )

        return {
            "usuario_id": usuario.id,
            "email": usuario.email,
            "perfil": perfil
        }

    except Exception:
        logger.exception(
            "Erro ao consultar perfil."
        )

        raise HTTPException(
            status_code=500,
            detail="Não foi possível consultar seu perfil."
        )


# =====================================
# PEDIDOS DO CLIENTE
# =====================================

@app.get("/api/cliente/pedidos")
def cliente_pedidos(
    usuario=Depends(obter_usuario)
):
    banco = obter_banco()

    try:
        resultado = (
            banco.table("pedidos")
            .select(
                "id,pais,produto,operador,numero,"
                "status,preco_brl,criado_em,atualizado_em"
            )
            .eq("usuario_id", usuario.id)
            .order("criado_em", desc=True)
            .limit(100)
            .execute()
        )

        pedidos = resultado.data or []

        return {
            "usuario_id": usuario.id,
            "total": len(pedidos),
            "pedidos": pedidos
        }

    except Exception:
        logger.exception(
            "Erro ao consultar pedidos."
        )

        raise HTTPException(
            status_code=500,
            detail="Não foi possível consultar seus pedidos."
        )


# =====================================
# CARTEIRA - CRIAR OU CONSULTAR
# =====================================

def obter_ou_criar_carteira(banco, usuario_id):
    try:
        resultado = (
            banco.table("carteiras")
            .select("user_id,saldo_centavos,criado_em,atualizado_em")
            .eq("user_id", usuario_id)
            .limit(1)
            .execute()
        )

        if resultado.data:
            return resultado.data[0]

        # Carteira nova começa com saldo zero.
        banco.table("carteiras").upsert(
            {
                "user_id": usuario_id,
                "saldo_centavos": 0
            },
            on_conflict="user_id",
            ignore_duplicates=True
        ).execute()

        resultado = (
            banco.table("carteiras")
            .select("user_id,saldo_centavos,criado_em,atualizado_em")
            .eq("user_id", usuario_id)
            .limit(1)
            .execute()
        )

        if not resultado.data:
            raise Exception("Carteira não encontrada após criação.")

        return resultado.data[0]

    except Exception:
        logger.exception(
            "Erro ao criar ou consultar carteira."
        )

        raise HTTPException(
            status_code=500,
            detail="Não foi possível carregar sua carteira."
        )


# =====================================
# CONSULTAR SALDO DO CLIENTE
# =====================================

@app.get("/api/cliente/carteira")
def cliente_carteira(
    usuario=Depends(obter_usuario)
):
    banco = obter_banco()

    carteira = obter_ou_criar_carteira(
        banco,
        usuario.id
    )

    saldo_centavos = int(
        carteira.get("saldo_centavos", 0)
    )

    saldo_brl = (
        Decimal(saldo_centavos) / Decimal("100")
    ).quantize(Decimal("0.01"))

    return {
        "usuario_id": usuario.id,
        "saldo_centavos": saldo_centavos,
        "saldo_brl": float(saldo_brl),
        "moeda": "BRL",
        "status": "ativa"
    }


# =====================================
# HISTÓRICO DE TRANSAÇÕES
# =====================================

@app.get("/api/cliente/transacoes")
def cliente_transacoes(
    usuario=Depends(obter_usuario)
):
    banco = obter_banco()

    try:
        resultado = (
            banco.table("carteira_transacoes")
            .select(
                "id,tipo,valor_centavos,status,"
                "referencia,descricao,criado_em"
            )
            .eq("user_id", usuario.id)
            .order("criado_em", desc=True)
            .limit(100)
            .execute()
        )

        transacoes = resultado.data or []

        for transacao in transacoes:
            centavos = int(
                transacao.get("valor_centavos", 0)
            )

            transacao["valor_brl"] = float(
                (
                    Decimal(centavos) / Decimal("100")
                ).quantize(Decimal("0.01"))
            )

        return {
            "usuario_id": usuario.id,
            "total": len(transacoes),
            "moeda": "BRL",
            "transacoes": transacoes
        }

    except Exception:
        logger.exception(
            "Erro ao consultar transações."
        )

        raise HTTPException(
            status_code=500,
            detail="Não foi possível consultar seu histórico financeiro."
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
        "margem_outros_servicos_brl": float(
            PROFIT_MARGIN_BRL
        )
    }


# =====================================
# PAÍSES
# =====================================

@app.get("/api/paises")
def paises():
    return sim5_get("/guest/countries")


# =====================================
# CATÁLOGO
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
# OFERTAS COM PREÇOS DZ SMS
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

    return adicionar_precos(
        dados,
        cotacao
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
# CONTA DO FORNECEDOR 5SIM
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
def consultar_ativacao(
    activation_id: str
):
    if not activation_id.isdigit():
        raise HTTPException(
            status_code=400,
            detail="Identificador inválido."
        )

    return sim5_get(
        f"/user/check/{activation_id}",
        autenticado=True
    )
