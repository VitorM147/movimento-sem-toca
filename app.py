"""
app.py — Movimento Sem Toca: landing + carrinho + checkout (Flask + SQLite)

Arquitetura baseada no exemplo carrinho-flask (USJT 2026-2):
  * a session guarda APENAS o identificador do carrinho (cart_id);
  * os itens ficam no SQLite (tabela itens_carrinho), ligados ao cart_id;
  * cada navegador tem o seu cart_id => cada visitante tem o seu carrinho;
  * atualizar a página (ou fechar e abrir o navegador) NÃO perde o carrinho;
  * toda ação (POST) termina em redirect — padrão POST-redirect-GET.

Rode com:   flask --app app run --debug
            http://127.0.0.1:5000/
"""

from __future__ import annotations

import hmac
import os
import secrets
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

from flask import (
    Flask, abort, flash, jsonify, redirect, render_template, request, session, url_for,
)

import validacao as v
from db import conexao, init_db
from pagamento import processar_pagamento

# ─── Configuração ─────────────────────────────────────────────────────────────

BASE = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("DB_PATH", BASE / "loja.db"))

# Dados da empresa (rodapé, WhatsApp, comprovante). Troque pelos reais.
EMPRESA = {
    "nome": "Movimento Sem Toca",
    "razao": "Movimento Sem Toca Controle de Pragas Ltda.",
    "cnpj": os.environ.get("EMPRESA_CNPJ", "00.000.000/0001-00"),
    "whatsapp": os.environ.get("WHATSAPP_NUMBER", "5511999999999"),
    "telefone": "(11) 99999-9999",
    "email": "contato@movimentosemtoca.com.br",
    "responsavel_tecnico": "[Nome], [Registro]",
}

MAX_QTD = 10
PERIODOS = ["Qualquer horário", "Manhã", "Tarde"]

HERO_SLIDES = [
    {"img": "/static/img/hero-1.jpg",
     "h1": "Você sente que a sua casa tem visitantes que não foram convidados comendo a sua comida?",
     "p": "Chame a gente para resolver esse pequeno problema."},
    {"img": "/static/img/hero-2.jpg",
     "h1": "Ratos e baratas não pedem licença para entrar.",
     "p": "A gente devolve o controle para você — com segurança e sem susto."},
    {"img": "/static/img/hero-3.jpg",
     "h1": "Sua família e seus pets merecem um ambiente livre de pragas.",
     "p": "Produtos seguros, aplicação responsável, resultado de verdade."},
    {"img": "/static/img/hero-4.jpg",
     "h1": "Discrição, tecnologia e resultado do primeiro contato à última isca revisada.",
     "p": "É assim que a gente trabalha, do diagnóstico ao relatório final."},
    {"img": "/static/img/hero-5.jpg",
     "h1": "Um diagnóstico bem feito pode ser o fim do problema que incomoda sua casa há meses.",
     "p": "Fale com um especialista e entenda o que está por trás da infestação."},
    {"img": "/static/img/hero-6.jpg",
     "h1": "Cidades mais limpas começam em cada endereço que a gente atende.",
     "p": "Junte-se aos milhares de moradores da Grande SP que já contam com a gente."},
]


def _chave_secreta() -> str:
    """SECRET_KEY do ambiente; em desenvolvimento, gera e guarda em .secret_key."""
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    arq = BASE / ".secret_key"
    if not arq.exists():
        arq.write_text(secrets.token_hex(32))
    return arq.read_text().strip()


def _senha_admin() -> str:
    """ADMIN_PASSWORD do ambiente; em desenvolvimento gera .admin_password e avisa no console."""
    if os.environ.get("ADMIN_PASSWORD"):
        return os.environ["ADMIN_PASSWORD"]
    arq = BASE / ".admin_password"
    if not arq.exists():
        arq.write_text(secrets.token_urlsafe(9))
        print(f"\n  >>> Senha do admin gerada: {arq.read_text()}  (arquivo {arq.name}) — painel em /admin\n")
    return arq.read_text().strip()


app = Flask(__name__)
app.secret_key = _chave_secreta()
app.config["DB_PATH"] = DB_PATH
app.config["ADMIN_PASSWORD"] = _senha_admin()
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE") == "1",  # use 1 em produção (HTTPS)
    PERMANENT_SESSION_LIFETIME=timedelta(days=365),
    MAX_CONTENT_LENGTH=64 * 1024,
)

init_db(DB_PATH)

from admin import bp as admin_bp  # noqa: E402
app.register_blueprint(admin_bp)


# ─── Sessão / CSRF ────────────────────────────────────────────────────────────

def get_cart_id() -> str:
    """A session guarda APENAS o identificador do carrinho — não os itens."""
    if "cart_id" not in session:
        session["cart_id"] = str(uuid.uuid4())
    session.permanent = True      # o cookie sobrevive ao fechar o navegador
    return session["cart_id"]


def csrf_token() -> str:
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]


@app.before_request
def verificar_csrf():
    """Todo POST precisa do token que está no formulário (evita POST forjado)."""
    if request.method == "POST":
        enviado = request.form.get("_csrf", "")
        if not enviado or not hmac.compare_digest(enviado, session.get("_csrf", "")):
            abort(400)


@app.after_request
def cabecalhos(resp):
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    if request.endpoint in {"ver_carrinho", "checkout", "pedido", "pedidos"}:
        resp.headers["Cache-Control"] = "no-store"     # páginas com dados pessoais
    return resp


# ─── Helpers de banco ─────────────────────────────────────────────────────────

def contar_itens(cart_id: str) -> int:
    """Soma total de unidades no carrinho (SUM no SQL)."""
    with conexao(DB_PATH) as conn:
        row = conn.execute(
            """SELECT COALESCE(SUM(i.quantidade), 0) AS n FROM itens_carrinho i
               JOIN planos p ON p.id = i.plano_id WHERE i.cart_id = ? AND p.ativo = 1""",
            (cart_id,),
        ).fetchone()
    return int(row["n"])


def _itens_na_conexao(conn, cart_id: str) -> list:
    return conn.execute(
        """
        SELECT i.plano_id, i.quantidade, p.nome, p.descricao, p.preco_centavos,
               p.recorrente, i.quantidade * p.preco_centavos AS subtotal_centavos
        FROM itens_carrinho AS i
        JOIN planos         AS p ON p.id = i.plano_id
        WHERE i.cart_id = ? AND p.ativo = 1
        ORDER BY p.ordem
        """,
        (cart_id,),
    ).fetchall()


def limpar_indisponiveis(cart_id: str) -> None:
    """Remove do carrinho itens que o admin ocultou e avisa o cliente."""
    with conexao(DB_PATH) as conn:
        ocultos = conn.execute(
            """SELECT p.id, p.nome FROM itens_carrinho i JOIN planos p ON p.id = i.plano_id
               WHERE i.cart_id = ? AND p.ativo = 0""", (cart_id,)).fetchall()
        for r in ocultos:
            conn.execute("DELETE FROM itens_carrinho WHERE cart_id = ? AND plano_id = ?",
                         (cart_id, r["id"]))
    for r in ocultos:
        flash(f"“{r['nome']}” não está mais disponível e saiu do seu carrinho.", "erro")


def listar_itens(cart_id: str) -> list:
    with conexao(DB_PATH) as conn:
        return _itens_na_conexao(conn, cart_id)


def total_centavos(itens) -> int:
    return sum(i["subtotal_centavos"] for i in itens)


# ─── Filtros e variáveis de template ──────────────────────────────────────────

def _agora() -> datetime:
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/Sao_Paulo"))
    except Exception:                       # Windows sem tzdata
        return datetime.now(timezone(timedelta(hours=-3)))


@app.template_filter("brl")
def brl(centavos) -> str:
    reais = f"{int(centavos) / 100:,.2f}"
    return "R$ " + reais.replace(",", "X").replace(".", ",").replace("X", ".")


@app.template_filter("brl0")
def brl0(centavos) -> str:
    """R$ 249 (sem centavos quando for valor redondo) — usado nos cards dos planos."""
    texto = brl(centavos)
    return texto[:-3] if texto.endswith(",00") else texto


@app.template_filter("dt")
def dt(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError):
        return iso or ""


@app.template_filter("data_br")
def data_br(iso: str) -> str:
    try:
        return date.fromisoformat(iso).strftime("%d/%m/%Y")
    except (TypeError, ValueError):
        return ""


@app.template_filter("doc_mask")
def doc_mask(doc: str) -> str:
    d = v.so_digitos(doc)
    if len(d) == 11:
        return f"***.***.***-{d[-2:]}"
    if len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    return doc


@app.context_processor
def contexto():
    """Disponível em TODOS os templates (o exemplo repassa `qtd` em cada render)."""
    return {
        "qtd": contar_itens(get_cart_id()),
        "empresa": EMPRESA,
        "csrf_token": csrf_token,
        "wa_link": lambda texto: f"https://wa.me/{EMPRESA['whatsapp']}?text={quote(texto)}",
    }


def _destino_seguro(destino: str | None, padrao: str) -> str:
    """Só aceita caminhos internos (evita open-redirect)."""
    if destino and destino.startswith("/") and not destino.startswith("//"):
        return destino
    return padrao


# ─── Landing ──────────────────────────────────────────────────────────────────

@app.get("/")
def index():
    with conexao(DB_PATH) as conn:
        planos = [dict(r) for r in conn.execute("SELECT * FROM planos WHERE ativo = 1 ORDER BY ordem")]
    for p in planos:
        p["bullets"] = p["itens"].split("|")
    return render_template(
        "index.html", planos=planos, slides=HERO_SLIDES, rmsp=v.RMSP_CIDADES,
    )


# ─── Carrinho ─────────────────────────────────────────────────────────────────

@app.post("/add")
def add():
    """Adiciona 1 unidade. Sem JavaScript: POST + redirect (como no exemplo).
    Com JavaScript (header X-Requested-With: fetch): responde JSON e a página não recarrega."""
    cart_id = get_cart_id()
    plano_id = request.form.get("plano_id", "")
    ajax = request.headers.get("X-Requested-With") == "fetch"
    mensagem, ok = "Plano não encontrado.", False
    with conexao(DB_PATH) as conn:
        plano = conn.execute("SELECT id, nome FROM planos WHERE id = ? AND ativo = 1", (plano_id,)).fetchone()
        if plano is not None:
            ok = True
            mensagem = f"{plano['nome']} adicionado ao carrinho."
            conn.execute(
                """
                INSERT INTO itens_carrinho (cart_id, plano_id, quantidade) VALUES (?, ?, 1)
                ON CONFLICT(cart_id, plano_id) DO UPDATE SET
                    quantidade = MIN(quantidade + 1, ?), atualizado_em = CURRENT_TIMESTAMP
                """,
                (cart_id, plano["id"], MAX_QTD),
            )
    if ajax:
        return jsonify(ok=ok, qtd=contar_itens(cart_id), mensagem=mensagem), (200 if ok else 404)
    flash(mensagem, "cart" if ok else "erro")
    return redirect(_destino_seguro(request.form.get("next"), url_for("index", _anchor="planos")))


@app.get("/carrinho")
def ver_carrinho():
    limpar_indisponiveis(get_cart_id())
    itens = listar_itens(get_cart_id())
    return render_template("carrinho.html", itens=itens, total=total_centavos(itens),
                           max_qtd=MAX_QTD,
                           tem_recorrente=any(i["recorrente"] for i in itens))


@app.post("/update")
def update():
    cart_id = get_cart_id()
    try:
        quantidade = int(request.form.get("quantidade", ""))
    except ValueError:
        flash("Quantidade inválida.", "erro")
        return redirect(url_for("ver_carrinho"))
    plano_id = request.form.get("plano_id", "")
    with conexao(DB_PATH) as conn:
        if quantidade <= 0:
            conn.execute("DELETE FROM itens_carrinho WHERE cart_id = ? AND plano_id = ?",
                         (cart_id, plano_id))
        else:
            conn.execute(
                "UPDATE itens_carrinho SET quantidade = ?, atualizado_em = CURRENT_TIMESTAMP "
                "WHERE cart_id = ? AND plano_id = ?",
                (min(quantidade, MAX_QTD), cart_id, plano_id),
            )
    return redirect(url_for("ver_carrinho"))


@app.post("/delete")
def delete():
    with conexao(DB_PATH) as conn:
        conn.execute("DELETE FROM itens_carrinho WHERE cart_id = ? AND plano_id = ?",
                     (get_cart_id(), request.form.get("plano_id", "")))
    flash("Item removido do carrinho.", "ok")
    return redirect(url_for("ver_carrinho"))


@app.post("/esvaziar")
def esvaziar():
    with conexao(DB_PATH) as conn:
        conn.execute("DELETE FROM itens_carrinho WHERE cart_id = ?", (get_cart_id(),))
    flash("Carrinho esvaziado.", "ok")
    return redirect(url_for("ver_carrinho"))


# ─── Checkout ─────────────────────────────────────────────────────────────────

CAMPOS_TEXTO = ["nome", "documento", "telefone", "email", "cep", "rua", "numero",
                "complemento", "bairro", "cidade", "uf", "referencia", "data_preferida"]


def _dados_salvos(cart_id: str) -> dict:
    """Como na Amazon: reaproveita os dados do último pedido deste navegador."""
    with conexao(DB_PATH) as conn:
        row = conn.execute(
            "SELECT * FROM pedidos WHERE cart_id = ? ORDER BY criado_em DESC LIMIT 1", (cart_id,)
        ).fetchone()
    if row is None:
        return {}
    return {c: row[c] for c in CAMPOS_TEXTO if c != "data_preferida"}


def _max_parcelas(itens) -> int:
    """Planos mensais são cobrados mês a mês; só o atendimento único parcela."""
    return 1 if any(i["recorrente"] for i in itens) else 3


def _validar_checkout(f, itens) -> tuple[dict, dict]:
    """Retorna (dados_limpos, erros). Valida TUDO no servidor."""
    erros: dict[str, str] = {}
    d = {c: (f.get(c) or "").strip() for c in CAMPOS_TEXTO}
    d["uf"] = d["uf"].upper()
    d["periodo"] = f.get("periodo", PERIODOS[0])
    d["metodo"] = f.get("metodo", "cartao")

    if not v.nome_completo_ok(d["nome"]):
        erros["nome"] = "Informe nome e sobrenome."
    if not v.documento_valido(d["documento"]):
        erros["documento"] = "CPF ou CNPJ inválido."
    d["documento"] = v.so_digitos(d["documento"])
    d["telefone"] = v.so_digitos(d["telefone"])
    if len(d["telefone"]) not in (10, 11):
        erros["telefone"] = "Informe um WhatsApp com DDD."
    if not v.email_valido(d["email"]):
        erros["email"] = "E-mail inválido."

    d["cep"] = v.so_digitos(d["cep"])
    if len(d["cep"]) != 8:
        erros["cep"] = "CEP inválido."
    for campo, rotulo, limite in (("rua", "a rua", 120), ("numero", "o número (ou S/N)", 10),
                                  ("bairro", "o bairro", 80), ("cidade", "a cidade", 80)):
        if not d[campo]:
            erros[campo] = f"Informe {rotulo}."
        elif len(d[campo]) > limite:
            erros[campo] = "Texto muito longo."
    if len(d["uf"]) != 2 or not d["uf"].isalpha():
        erros["uf"] = "UF inválida."
    elif d["cidade"] and "cidade" not in erros and not v.cidade_atendida(d["cidade"], d["uf"]):
        erros["cidade"] = "Ainda não atendemos esta cidade. Fale com a gente pelo WhatsApp."
    if len(d["complemento"]) > 60:
        erros["complemento"] = "Máximo de 60 caracteres."
    if len(d["referencia"]) > 80:
        erros["referencia"] = "Máximo de 80 caracteres."

    if d["data_preferida"]:
        try:
            dia = date.fromisoformat(d["data_preferida"])
            hoje = _agora().date()
            if not hoje + timedelta(days=1) <= dia <= hoje + timedelta(days=180):
                raise ValueError
        except ValueError:
            erros["data_preferida"] = "Escolha uma data a partir de amanhã (até 6 meses)."
    if d["periodo"] not in PERIODOS:
        erros["periodo"] = "Período inválido."

    d["parcelas"] = 1
    d["bandeira"] = d["final"] = ""
    d["numero_cartao"] = ""
    if d["metodo"] not in ("cartao", "pix"):
        erros["metodo"] = "Escolha a forma de pagamento."
    elif d["metodo"] == "cartao":
        numero = v.so_digitos(f.get("cartao_numero", ""))
        band = v.bandeira(numero)
        if not v.luhn_ok(numero):
            erros["cartao_numero"] = "Número de cartão inválido."
        if not v.nome_completo_ok(f.get("cartao_nome", "").strip()):
            erros["cartao_nome"] = "Informe o nome como está no cartão."
        if not v.validade_ok(f.get("cartao_validade", ""), _agora().date()):
            erros["cartao_validade"] = "Validade inválida ou vencida."
        if not v.cvv_ok(f.get("cartao_cvv", ""), band):
            erros["cartao_cvv"] = f"CVV com {4 if band == 'American Express' else 3} dígitos."
        try:
            d["parcelas"] = int(f.get("parcelas", "1"))
        except ValueError:
            d["parcelas"] = 0
        if not 1 <= d["parcelas"] <= _max_parcelas(itens):
            erros["parcelas"] = "Número de parcelas inválido."
        d["bandeira"], d["final"], d["numero_cartao"] = band, numero[-4:], numero
    return d, erros


def _novo_id_pedido(conn) -> str:
    while True:
        pid = f"MST-{_agora():%Y%m%d}-{secrets.token_hex(2).upper()}"
        if conn.execute("SELECT 1 FROM pedidos WHERE id = ?", (pid,)).fetchone() is None:
            return pid


@app.route("/checkout", methods=["GET", "POST"])
def checkout():
    cart_id = get_cart_id()
    limpar_indisponiveis(cart_id)
    itens = listar_itens(cart_id)
    if not itens:
        flash("Seu carrinho está vazio. Escolha um plano para continuar.", "erro")
        return redirect(url_for("index", _anchor="planos"))

    contexto_tpl = dict(itens=itens, total=total_centavos(itens), erros={},
                        max_parcelas=_max_parcelas(itens), periodos=PERIODOS,
                        amanha=(_agora().date() + timedelta(days=1)).isoformat(),
                        rmsp=v.RMSP_CIDADES)

    if request.method == "GET":
        return render_template("checkout.html", form={**_dados_salvos(cart_id)}, **contexto_tpl)

    dados, erros = _validar_checkout(request.form, itens)
    form = {c: request.form.get(c, "") for c in CAMPOS_TEXTO}
    form.update(periodo=dados["periodo"], metodo=dados["metodo"], parcelas=str(dados["parcelas"]))
    if erros:
        flash("Revise os campos destacados.", "erro")
        return render_template("checkout.html", form=form, **{**contexto_tpl, "erros": erros}), 422

    # 1) cobra (simulado). Cartão recusado => volta para o formulário, carrinho intacto.
    resultado = processar_pagamento(dados["metodo"], total_centavos(itens), dados["numero_cartao"])
    if not resultado.aprovado:
        flash(resultado.mensagem, "erro")
        return render_template("checkout.html", form=form,
                               **{**contexto_tpl, "erros": {"cartao_numero": resultado.mensagem}}), 402

    # 2) grava o pedido e esvazia o carrinho numa transação só.
    with conexao(DB_PATH) as conn:
        conn.execute("BEGIN IMMEDIATE")
        itens_agora = _itens_na_conexao(conn, cart_id)      # relê: o carrinho pode ter mudado
        if not itens_agora or total_centavos(itens_agora) != total_centavos(itens):
            flash("Seu carrinho mudou durante a compra. Revise e tente de novo.", "erro")
            return redirect(url_for("ver_carrinho"))
        pid = _novo_id_pedido(conn)
        conn.execute(
            """
            INSERT INTO pedidos (id, cart_id, criado_em, nome, documento, email, telefone,
                cep, rua, numero, complemento, bairro, cidade, uf, referencia,
                data_preferida, periodo, pagamento_metodo, pagamento_bandeira,
                pagamento_final, parcelas, total_centavos, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (pid, cart_id, _agora().isoformat(timespec="seconds"), dados["nome"],
             dados["documento"], dados["email"], dados["telefone"], dados["cep"], dados["rua"],
             dados["numero"], dados["complemento"], dados["bairro"], dados["cidade"], dados["uf"],
             dados["referencia"], dados["data_preferida"], dados["periodo"], dados["metodo"],
             dados["bandeira"], dados["final"], dados["parcelas"], total_centavos(itens_agora),
             resultado.status),
        )
        conn.executemany(
            "INSERT INTO itens_pedido (pedido_id, plano_id, nome, preco_centavos, recorrente, quantidade) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [(pid, i["plano_id"], i["nome"], i["preco_centavos"], i["recorrente"], i["quantidade"])
             for i in itens_agora],
        )
        conn.execute("DELETE FROM itens_carrinho WHERE cart_id = ?", (cart_id,))
    return redirect(url_for("pedido", pedido_id=pid))


# ─── Pedidos ──────────────────────────────────────────────────────────────────

def _mensagem_whatsapp(ped, itens) -> str:
    linhas = [f"Olá, acabei de fazer o pedido {ped['id']} no site."]
    linhas += [f"- {i['quantidade']}x {i['nome']}" for i in itens]
    local = f"{ped['rua']}, {ped['numero']}" + (f" - {ped['complemento']}" if ped["complemento"] else "")
    linhas += [f"Total: {brl(ped['total_centavos'])}", f"Nome: {ped['nome']}",
               f"Endereço: {local} - {ped['bairro']}, {ped['cidade']}/{ped['uf']} - CEP {ped['cep']}"]
    if ped["data_preferida"]:
        linhas.append(f"Data preferida: {data_br(ped['data_preferida'])} ({ped['periodo']})")
    return "\n".join(linhas)


@app.get("/pedido/<pedido_id>")
def pedido(pedido_id: str):
    with conexao(DB_PATH) as conn:
        # cart_id na consulta: um pedido só é visível para o navegador que o fez
        ped = conn.execute("SELECT * FROM pedidos WHERE id = ? AND cart_id = ?",
                           (pedido_id, get_cart_id())).fetchone()
        if ped is None:
            abort(404)
        itens = conn.execute("SELECT * FROM itens_pedido WHERE pedido_id = ? ORDER BY nome",
                             (pedido_id,)).fetchall()
    return render_template("pedido.html", ped=ped, itens=itens,
                           msg_wa=_mensagem_whatsapp(ped, itens))


@app.get("/pedidos")
def pedidos():
    with conexao(DB_PATH) as conn:
        lista = conn.execute(
            """
            SELECT p.id, p.criado_em, p.total_centavos, p.status,
                   GROUP_CONCAT(i.quantidade || ' × ' || i.nome, ', ') AS resumo
            FROM pedidos p JOIN itens_pedido i ON i.pedido_id = p.id
            WHERE p.cart_id = ? GROUP BY p.id ORDER BY p.criado_em DESC
            """,
            (get_cart_id(),),
        ).fetchall()
    return render_template("pedidos.html", pedidos=lista)


# ─── Erros ────────────────────────────────────────────────────────────────────

@app.errorhandler(400)
def erro_400(_e):
    return render_template(
        "erro.html", titulo="Sessão expirada",
        texto="Não conseguimos confirmar este envio. Recarregue a página e tente de novo."), 400


@app.errorhandler(404)
def erro_404(_e):
    return render_template("erro.html", titulo="Página não encontrada",
                           texto="O endereço não existe ou o pedido não pertence a este navegador."), 404


# ─── Entrypoint ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app.run(debug=True)
