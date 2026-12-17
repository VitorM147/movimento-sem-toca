"""
admin.py — Área administrativa para cadastrar e gerenciar os itens (planos/serviços).

  /admin            lista de itens
  /admin/novo       cadastrar item
  /admin/<id>/editar, /ativo, /excluir

Segurança:
  * senha vem de ADMIN_PASSWORD (ou é gerada em .admin_password na 1ª execução);
  * tentativas de login limitadas por IP (5 erros => bloqueio de 15 min);
  * todos os POSTs já passam pela verificação de CSRF do app;
  * páginas com Cache-Control: no-store e fora da indexação (noindex);
  * itens vendidos NUNCA são apagados (o pedido guarda uma foto, mas a FK protege):
    para tirar do site, use "Ocultar".
"""

from __future__ import annotations

import hmac
import time
from functools import wraps

from flask import (Blueprint, abort, current_app, flash, redirect, render_template,
                   request, session, url_for)

import validacao as v
from db import conexao

bp = Blueprint("admin", __name__, url_prefix="/admin")

_FALHAS: dict[str, list[float]] = {}
MAX_FALHAS, JANELA = 5, 15 * 60


def _db():
    return conexao(current_app.config["DB_PATH"])


def _ip() -> str:
    return request.remote_addr or "?"


def _bloqueado() -> bool:
    agora = time.time()
    tentativas = [t for t in _FALHAS.get(_ip(), []) if agora - t < JANELA]
    _FALHAS[_ip()] = tentativas
    return len(tentativas) >= MAX_FALHAS


def admin_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if not session.get("admin"):
            return redirect(url_for("admin.login", next=request.path))
        return fn(*a, **kw)
    return wrapper


@bp.after_request
def _sem_cache(resp):
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["X-Robots-Tag"] = "noindex, nofollow"
    return resp


# ─── Login ────────────────────────────────────────────────────────────────────

@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        if _bloqueado():
            flash("Muitas tentativas. Aguarde 15 minutos.", "erro")
            return render_template("admin/login.html"), 429
        enviada = request.form.get("senha", "")
        esperada = current_app.config["ADMIN_PASSWORD"]
        if hmac.compare_digest(enviada.encode(), esperada.encode()):
            _FALHAS.pop(_ip(), None)
            session["admin"] = True
            destino = request.args.get("next", "")
            if not destino.startswith("/admin") or destino.startswith("//"):
                destino = url_for("admin.lista")
            return redirect(destino)
        _FALHAS.setdefault(_ip(), []).append(time.time())
        flash("Senha incorreta.", "erro")
        return render_template("admin/login.html"), 401
    return render_template("admin/login.html")


@bp.post("/sair")
def sair():
    session.pop("admin", None)
    flash("Você saiu da área administrativa.", "ok")
    return redirect(url_for("index"))


# ─── Lista ────────────────────────────────────────────────────────────────────

@bp.get("/")
@admin_required
def lista():
    with _db() as conn:
        itens = conn.execute(
            """
            SELECT p.*, (SELECT COUNT(*) FROM itens_pedido ip WHERE ip.plano_id = p.id) AS vendas
            FROM planos p ORDER BY p.ordem, p.nome
            """
        ).fetchall()
    return render_template("admin/lista.html", itens=itens)


# ─── Formulário (novo / editar) ───────────────────────────────────────────────

def _ler_form(f) -> tuple[dict, dict]:
    erros: dict[str, str] = {}
    nome = " ".join(f.get("nome", "").split())
    descricao = " ".join(f.get("descricao", "").split())
    preco = v.parse_preco(f.get("preco", ""))
    bullets = [" ".join(l.replace("|", "/").split()) for l in f.get("itens", "").splitlines()]
    bullets = [b for b in bullets if b]
    ordem_txt = f.get("ordem", "").strip()

    if not 3 <= len(nome) <= 60:
        erros["nome"] = "Informe o nome (3 a 60 caracteres)."
    if not 3 <= len(descricao) <= 160:
        erros["descricao"] = "Informe uma descrição curta (3 a 160 caracteres)."
    if preco is None or not 100 <= preco <= 9_999_999:
        erros["preco"] = "Preço inválido. Use o formato 129,90 (mínimo R$ 1,00)."
    if not 1 <= len(bullets) <= 8 or any(len(b) > 80 for b in bullets):
        erros["itens"] = "Liste de 1 a 8 benefícios, um por linha (até 80 caracteres cada)."
    if ordem_txt and not (ordem_txt.isdigit() and int(ordem_txt) <= 999):
        erros["ordem"] = "Ordem deve ser um número de 0 a 999."

    dados = dict(
        nome=nome, descricao=descricao, preco_centavos=preco or 0,
        recorrente=1 if f.get("recorrente") else 0,
        destaque=1 if f.get("destaque") else 0,
        ativo=1 if f.get("ativo") else 0,
        itens="|".join(bullets),
        ordem=int(ordem_txt) if ordem_txt.isdigit() else None,
    )
    return dados, erros


def _form_de_registro(r) -> dict:
    return dict(nome=r["nome"], descricao=r["descricao"],
                preco=f"{r['preco_centavos'] / 100:.2f}".replace(".", ","),
                recorrente=r["recorrente"], destaque=r["destaque"], ativo=r["ativo"],
                itens="\n".join(r["itens"].split("|")), ordem=r["ordem"])


def _form_de_post(f) -> dict:
    return dict(nome=f.get("nome", ""), descricao=f.get("descricao", ""),
                preco=f.get("preco", ""), recorrente=bool(f.get("recorrente")),
                destaque=bool(f.get("destaque")), ativo=bool(f.get("ativo")),
                itens=f.get("itens", ""), ordem=f.get("ordem", ""))


def _id_unico(conn, nome: str) -> str:
    base = v.slug(nome) or "item"
    novo, n = base, 2
    while conn.execute("SELECT 1 FROM planos WHERE id = ?", (novo,)).fetchone():
        novo, n = f"{base}-{n}", n + 1
    return novo


def _salvar_destaque(conn, plano_id: str, destaque: int) -> None:
    if destaque:    # só um plano pode ser o "Mais escolhido"
        conn.execute("UPDATE planos SET destaque = 0 WHERE id != ?", (plano_id,))


@bp.route("/novo", methods=["GET", "POST"])
@admin_required
def novo():
    if request.method == "GET":
        return render_template("admin/form.html", form=dict(ativo=True, ordem=""),
                               erros={}, item=None)
    dados, erros = _ler_form(request.form)
    if erros:
        flash("Revise os campos destacados.", "erro")
        return render_template("admin/form.html", form=_form_de_post(request.form),
                               erros=erros, item=None), 422
    with _db() as conn:
        pid = _id_unico(conn, dados["nome"])
        if dados["ordem"] is None:
            dados["ordem"] = conn.execute("SELECT COALESCE(MAX(ordem), 0) + 1 FROM planos").fetchone()[0]
        conn.execute(
            """INSERT INTO planos (id, nome, descricao, preco_centavos, recorrente,
                                   destaque, itens, ordem, ativo)
               VALUES (:id, :nome, :descricao, :preco_centavos, :recorrente,
                       :destaque, :itens, :ordem, :ativo)""",
            {**dados, "id": pid},
        )
        _salvar_destaque(conn, pid, dados["destaque"])
    flash(f"Item “{dados['nome']}” cadastrado.", "ok")
    return redirect(url_for("admin.lista"))


@bp.route("/<plano_id>/editar", methods=["GET", "POST"])
@admin_required
def editar(plano_id: str):
    with _db() as conn:
        item = conn.execute("SELECT * FROM planos WHERE id = ?", (plano_id,)).fetchone()
        if item is None:
            abort(404)
        if request.method == "GET":
            return render_template("admin/form.html", form=_form_de_registro(item),
                                   erros={}, item=item)
        dados, erros = _ler_form(request.form)
        if erros:
            flash("Revise os campos destacados.", "erro")
            return render_template("admin/form.html", form=_form_de_post(request.form),
                                   erros=erros, item=item), 422
        if dados["ordem"] is None:
            dados["ordem"] = item["ordem"]
        conn.execute(
            """UPDATE planos SET nome=:nome, descricao=:descricao, preco_centavos=:preco_centavos,
                   recorrente=:recorrente, destaque=:destaque, itens=:itens, ordem=:ordem,
                   ativo=:ativo WHERE id=:id""",
            {**dados, "id": plano_id},
        )
        _salvar_destaque(conn, plano_id, dados["destaque"])
    flash("Item atualizado. Pedidos antigos mantêm o preço da época da compra.", "ok")
    return redirect(url_for("admin.lista"))


@bp.post("/<plano_id>/ativo")
@admin_required
def alternar_ativo(plano_id: str):
    with _db() as conn:
        item = conn.execute("SELECT nome, ativo FROM planos WHERE id = ?", (plano_id,)).fetchone()
        if item is None:
            abort(404)
        novo_estado = 0 if item["ativo"] else 1
        conn.execute("UPDATE planos SET ativo = ? WHERE id = ?", (novo_estado, plano_id))
    flash(f"“{item['nome']}” agora está {'visível' if novo_estado else 'oculto'} no site.", "ok")
    return redirect(url_for("admin.lista"))


@bp.post("/<plano_id>/excluir")
@admin_required
def excluir(plano_id: str):
    with _db() as conn:
        item = conn.execute("SELECT nome FROM planos WHERE id = ?", (plano_id,)).fetchone()
        if item is None:
            abort(404)
        vendido = conn.execute("SELECT 1 FROM itens_pedido WHERE plano_id = ? LIMIT 1",
                               (plano_id,)).fetchone()
        if vendido:
            flash("Este item já foi vendido e não pode ser excluído. Use “Ocultar”.", "erro")
            return redirect(url_for("admin.lista"))
        conn.execute("DELETE FROM itens_carrinho WHERE plano_id = ?", (plano_id,))
        conn.execute("DELETE FROM planos WHERE id = ?", (plano_id,))
    flash(f"“{item['nome']}” excluído.", "ok")
    return redirect(url_for("admin.lista"))
