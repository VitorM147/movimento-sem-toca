"""
db.py — Acesso SQLite (stdlib).

Mesma ideia do exemplo carrinho-flask: queries SEMPRE parametrizadas com ?,
row_factory = sqlite3.Row e PRAGMA foreign_keys = ON.

Diferenças em relação ao exemplo:
  * `conexao()` é um context manager que faz commit/rollback E fecha a conexão
    (o `with sqlite3.connect()` puro só faz commit e deixa a conexão aberta).
  * Dinheiro em CENTAVOS (INTEGER), nunca em float — evita 0.1 + 0.2 != 0.3.
  * O pedido guarda uma "foto" (nome e preço) dos itens no momento da compra.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

# ─── Schema ───────────────────────────────────────────────────────────────────

SCHEMA = """
CREATE TABLE IF NOT EXISTS planos (
    id              TEXT    PRIMARY KEY,
    nome            TEXT    NOT NULL,
    descricao       TEXT    NOT NULL,
    preco_centavos  INTEGER NOT NULL CHECK (preco_centavos > 0),
    recorrente      INTEGER NOT NULL DEFAULT 0,      -- 1 = cobrança mensal
    destaque        INTEGER NOT NULL DEFAULT 0,      -- 1 = "Mais escolhido"
    itens           TEXT    NOT NULL,                -- bullets separados por |
    ordem           INTEGER NOT NULL DEFAULT 0,
    ativo           INTEGER NOT NULL DEFAULT 1       -- 0 = oculto no site
);

-- O carrinho de cada visitante. A session guarda SÓ o cart_id; os itens ficam aqui.
CREATE TABLE IF NOT EXISTS itens_carrinho (
    cart_id        TEXT    NOT NULL,
    plano_id       TEXT    NOT NULL,
    quantidade     INTEGER NOT NULL CHECK (quantidade BETWEEN 1 AND 10),
    atualizado_em  TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (cart_id, plano_id),
    FOREIGN KEY (plano_id) REFERENCES planos(id)
);

-- Pedido finalizado. NUNCA guardamos número completo do cartão, CVV ou validade:
-- só bandeira e os 4 últimos dígitos.
CREATE TABLE IF NOT EXISTS pedidos (
    id                  TEXT    PRIMARY KEY,         -- ex.: MST-20261005-K7QF
    cart_id             TEXT    NOT NULL,            -- dono do pedido (sessão)
    criado_em           TEXT    NOT NULL,            -- ISO 8601 com fuso
    nome                TEXT    NOT NULL,
    documento           TEXT    NOT NULL,            -- CPF/CNPJ só dígitos
    email               TEXT    NOT NULL,
    telefone            TEXT    NOT NULL,
    cep                 TEXT    NOT NULL,
    rua                 TEXT    NOT NULL,
    numero              TEXT    NOT NULL,
    complemento         TEXT    NOT NULL DEFAULT '',
    bairro              TEXT    NOT NULL,
    cidade              TEXT    NOT NULL,
    uf                  TEXT    NOT NULL,
    referencia          TEXT    NOT NULL DEFAULT '',
    data_preferida      TEXT    NOT NULL DEFAULT '',
    periodo             TEXT    NOT NULL DEFAULT 'Qualquer horário',
    pagamento_metodo    TEXT    NOT NULL,            -- cartao | pix
    pagamento_bandeira  TEXT    NOT NULL DEFAULT '',
    pagamento_final     TEXT    NOT NULL DEFAULT '',
    parcelas            INTEGER NOT NULL DEFAULT 1,
    total_centavos      INTEGER NOT NULL,
    status              TEXT    NOT NULL,            -- pago_simulado | aguardando_pagamento
    nfse_status         TEXT    NOT NULL DEFAULT 'pendente'
);
CREATE INDEX IF NOT EXISTS idx_pedidos_cart ON pedidos (cart_id, criado_em);

CREATE TABLE IF NOT EXISTS itens_pedido (
    pedido_id       TEXT    NOT NULL,
    plano_id        TEXT    NOT NULL,
    nome            TEXT    NOT NULL,
    preco_centavos  INTEGER NOT NULL,
    recorrente      INTEGER NOT NULL,
    quantidade      INTEGER NOT NULL,
    PRIMARY KEY (pedido_id, plano_id),
    FOREIGN KEY (pedido_id) REFERENCES pedidos(id)
);
"""

# ─── Seed (catálogo de planos) ────────────────────────────────────────────────
# (id, nome, descricao, preco_centavos, recorrente, destaque, itens, ordem)

SEED = [
    ("unico", "Atendimento Único", "Ideal para resolver um problema pontual.",
     24900, 0, 0, "1 visita técnica|Diagnóstico completo|Aplicação segura", 1),
    ("mensal", "Mensal", "Monitoramento contínuo do ambiente.",
     12900, 1, 0, "Visitas mensais|Revisão de iscas|Relatório do atendimento", 2),
    ("trimestral", "Trimestral", "O melhor equilíbrio entre custo e proteção.",
     9900, 1, 1, "Visitas trimestrais|Garantia estendida|Suporte prioritário", 3),
    ("semestral", "Semestral", "Economia e tranquilidade no médio prazo.",
     8400, 1, 0, "Visitas semestrais|Prioridade de atendimento|Relatórios periódicos", 4),
    ("anual", "Anual", "Proteção completa o ano todo.",
     6900, 1, 0, "Visitas programadas|Suporte prioritário|Desconto no valor total", 5),
]

# ─── Funções ──────────────────────────────────────────────────────────────────


def _abrir(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def conexao(db_path: Path):
    """commit se tudo deu certo, rollback se der erro, e SEMPRE fecha."""
    conn = _abrir(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path, *, seed: bool = True) -> None:
    """Cria o schema. O catálogo inicial (SEED) é gravado UMA única vez
    (PRAGMA user_version), para que reiniciar o servidor nunca desfaça o que o
    administrador cadastrou ou editou. Seguro chamar mais de uma vez."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with conexao(db_path) as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        # migração: bancos criados antes do admin não tinham a coluna `ativo`
        colunas = {r["name"] for r in conn.execute("PRAGMA table_info(planos)")}
        if "ativo" not in colunas:
            conn.execute("ALTER TABLE planos ADD COLUMN ativo INTEGER NOT NULL DEFAULT 1")
        if seed and conn.execute("PRAGMA user_version").fetchone()[0] < 1:
            conn.executemany(
                """
                INSERT OR IGNORE INTO planos
                    (id, nome, descricao, preco_centavos, recorrente, destaque, itens, ordem)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                SEED,
            )
            conn.execute("PRAGMA user_version = 1")
