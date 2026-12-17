import re

import app as app_module
import validacao as v
from db import conexao

SENHA = "senha-admin-teste"


def token(c):
    c.get("/")
    with c.session_transaction() as s:
        return s["_csrf"]


def post(c, url, dados=None, **kw):
    return c.post(url, data={"_csrf": token(c), **(dados or {})}, **kw)


def entrar(c):
    return post(c, "/admin/login", {"senha": SENHA})


NOVO = dict(nome="Plano Bimestral", descricao="Visitas a cada dois meses.", preco="1.299,90",
            itens="Visita bimestral\nRelatório", ordem="", recorrente="on", ativo="on")


def plano(pid):
    with conexao(app_module.DB_PATH) as conn:
        return conn.execute("SELECT * FROM planos WHERE id = ?", (pid,)).fetchone()


def test_parse_preco_e_slug():
    assert v.parse_preco("129,90") == 12990
    assert v.parse_preco("1.299,90") == 129990
    assert v.parse_preco("129.90") == 12990
    assert v.parse_preco("129") == 12900
    assert v.parse_preco("R$ 99,5") == 9950
    for ruim in ("", "abc", "1,234", "-5", "1,2,3"):
        assert v.parse_preco(ruim) is None
    assert v.slug("Plano Bimestral Pró!") == "plano-bimestral-pro"


def test_admin_exige_login(cliente):
    for url in ("/admin/", "/admin/novo", "/admin/mensal/editar"):
        r = cliente.get(url)
        assert r.status_code == 302 and "/admin/login" in r.headers["Location"]
    assert post(cliente, "/admin/mensal/ativo").status_code == 302
    assert plano("mensal")["ativo"] == 1


def test_login_errado_e_bloqueio(cliente):
    for _ in range(5):
        assert post(cliente, "/admin/login", {"senha": "x"}).status_code == 401
    assert post(cliente, "/admin/login", {"senha": SENHA}).status_code == 429


def test_post_sem_csrf_recusado(cliente):
    assert cliente.post("/admin/login", data={"senha": SENHA}).status_code == 400


def test_cadastrar_item_aparece_no_site(cliente):
    entrar(cliente)
    r = post(cliente, "/admin/novo", NOVO)
    assert r.status_code == 302
    p = plano("plano-bimestral")
    assert p["preco_centavos"] == 129990 and p["recorrente"] == 1
    assert p["itens"] == "Visita bimestral|Relatório" and p["ordem"] == 6
    html = cliente.get("/").get_data(as_text=True)
    assert "Plano Bimestral" in html


def test_validacao_do_formulario(cliente):
    entrar(cliente)
    r = post(cliente, "/admin/novo", {**NOVO, "nome": "x", "preco": "abc", "itens": ""})
    assert r.status_code == 422
    html = r.get_data(as_text=True)
    assert "Informe o nome" in html and "Preço inválido" in html and "Liste de 1 a 8" in html
    assert plano("x") is None


def test_id_duplicado_ganha_sufixo(cliente):
    entrar(cliente)
    post(cliente, "/admin/novo", NOVO)
    post(cliente, "/admin/novo", NOVO)
    assert plano("plano-bimestral") and plano("plano-bimestral-2")


def test_xss_no_nome_e_escapado(cliente):
    entrar(cliente)
    post(cliente, "/admin/novo", {**NOVO, "nome": "<script>alert(1)</script>"})
    assert "<script>alert(1)</script>" not in cliente.get("/").get_data(as_text=True)


def test_editar_nao_altera_pedido_antigo(cliente):
    post(cliente, "/add", {"plano_id": "mensal"})
    entrar(cliente)
    post(cliente, "/admin/mensal/editar", {**NOVO, "nome": "Mensal Plus", "preco": "150,00"})
    assert plano("mensal")["preco_centavos"] == 15000 and plano("mensal")["nome"] == "Mensal Plus"


def test_so_um_destaque(cliente):
    entrar(cliente)
    post(cliente, "/admin/novo", {**NOVO, "destaque": "on"})
    with conexao(app_module.DB_PATH) as conn:
        n = conn.execute("SELECT COUNT(*) FROM planos WHERE destaque = 1").fetchone()[0]
    assert n == 1 and plano("plano-bimestral")["destaque"] == 1


def test_ocultar_remove_do_site_add_e_carrinho(cliente, outro_cliente):
    post(outro_cliente, "/add", {"plano_id": "anual"})
    assert 'name="plano_id" value="anual"' in outro_cliente.get("/").get_data(as_text=True)
    entrar(cliente)
    post(cliente, "/admin/anual/ativo")
    assert plano("anual")["ativo"] == 0
    assert 'name="plano_id" value="anual"' not in cliente.get("/").get_data(as_text=True)
    assert post(cliente, "/add", {"plano_id": "anual"}).status_code == 302   # flash de erro
    r = outro_cliente.get("/carrinho")
    assert "não está mais disponível" in r.get_data(as_text=True)
    assert outro_cliente.get("/checkout").status_code == 302    # carrinho ficou vazio
    post(cliente, "/admin/anual/ativo")                         # mostrar de novo
    assert plano("anual")["ativo"] == 1


def test_excluir_so_se_nunca_vendido(cliente):
    entrar(cliente)
    post(cliente, "/admin/novo", NOVO)
    post(cliente, "/admin/plano-bimestral/excluir")
    assert plano("plano-bimestral") is None
    with conexao(app_module.DB_PATH) as conn:
        conn.execute("INSERT INTO pedidos (id,cart_id,criado_em,nome,documento,email,telefone,cep,rua,numero,bairro,cidade,uf,pagamento_metodo,total_centavos,status) "
                     "VALUES ('P1','c','2026','n','1','e','t','c','r','1','b','c','SP','pix',1,'x')")
        conn.execute("INSERT INTO itens_pedido VALUES ('P1','unico','n',1,0,1)")
    post(cliente, "/admin/unico/excluir")
    assert plano("unico") is not None
    with conexao(app_module.DB_PATH) as conn:
        conn.execute("DELETE FROM itens_pedido"); conn.execute("DELETE FROM pedidos")


def test_reiniciar_nao_desfaz_edicoes(cliente):
    from db import init_db
    entrar(cliente)
    post(cliente, "/admin/mensal/editar", {**NOVO, "nome": "Mensal Editado", "preco": "99,00"})
    init_db(app_module.DB_PATH)
    assert plano("mensal")["nome"] == "Mensal Editado"


def test_admin_nao_cacheavel(cliente):
    entrar(cliente)
    r = cliente.get("/admin/")
    assert r.headers["Cache-Control"] == "no-store" and "noindex" in r.headers["X-Robots-Tag"]


def test_formularios_do_admin_trazem_token_csrf(cliente):
    html = cliente.get("/admin/login").get_data(as_text=True)
    assert re.search(r'name="_csrf" value="[0-9a-f]{32}"', html)
    entrar(cliente)
    assert re.search(r'name="_csrf" value="[0-9a-f]{32}"', cliente.get("/admin/").get_data(as_text=True))
