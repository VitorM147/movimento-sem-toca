import os
import sys
import tempfile
from pathlib import Path

import pytest

# Banco e chave de teste ANTES de importar o app (ele cria o schema ao importar).
_tmp = tempfile.mkdtemp(prefix="mst-test-")
os.environ["DB_PATH"] = str(Path(_tmp) / "teste.db")
os.environ["SECRET_KEY"] = "chave-so-para-testes"
os.environ["ADMIN_PASSWORD"] = "senha-admin-teste"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app as app_module  # noqa: E402
from db import SEED, conexao  # noqa: E402


@pytest.fixture(autouse=True)
def banco_limpo():
    with conexao(app_module.DB_PATH) as conn:
        conn.execute("DELETE FROM itens_pedido")
        conn.execute("DELETE FROM pedidos")
        conn.execute("DELETE FROM itens_carrinho")
        conn.execute("DELETE FROM planos WHERE id NOT IN ('unico','mensal','trimestral','semestral','anual')")
        conn.execute("UPDATE planos SET ativo = 1")
        for (pid, nome, desc, preco, rec, dest, itens, ordem) in SEED:   # restaura o catálogo
            conn.execute("UPDATE planos SET nome=?, descricao=?, preco_centavos=?, recorrente=?, "
                         "destaque=?, itens=?, ordem=? WHERE id=?",
                         (nome, desc, preco, rec, dest, itens, ordem, pid))
    import admin
    admin._FALHAS.clear()
    yield


@pytest.fixture()
def cliente():
    """Um navegador: tem o seu próprio cookie de sessão."""
    app_module.app.config["TESTING"] = True
    return app_module.app.test_client()


@pytest.fixture()
def outro_cliente():
    return app_module.app.test_client()
