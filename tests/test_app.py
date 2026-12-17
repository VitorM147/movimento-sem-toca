import sqlite3

import app as app_module
import validacao as v
from db import conexao


# ─── helpers ──────────────────────────────────────────────────────────────────

def token(c):
    c.get("/")
    with c.session_transaction() as s:
        return s["_csrf"]


def post(c, url, **dados):
    return c.post(url, data={"_csrf": token(c), **dados})


def itens_no_banco(cart_id):
    with conexao(app_module.DB_PATH) as conn:
        return {r["plano_id"]: r["quantidade"] for r in
                conn.execute("SELECT plano_id, quantidade FROM itens_carrinho WHERE cart_id = ?", (cart_id,))}


def cart_id_de(c):
    with c.session_transaction() as s:
        return s["cart_id"]


def checkout_valido(**extra):
    d = dict(nome="Maria Silva", documento="529.982.247-25", telefone="(11) 98765-4321",
             email="maria@email.com", cep="01310-100", rua="Avenida Paulista", numero="1000",
             complemento="Apto 42, Bloco B", bairro="Bela Vista", cidade="São Paulo", uf="SP",
             periodo="Qualquer horário", metodo="cartao", cartao_numero="4111 1111 1111 1111",
             cartao_nome="MARIA SILVA", cartao_validade="12/45", cartao_cvv="123", parcelas="1")
    d.update(extra)
    return d


# ─── carrinho ─────────────────────────────────────────────────────────────────

def test_landing_lista_os_5_planos_do_banco(cliente):
    html = cliente.get("/").get_data(as_text=True)
    for nome in ("Atendimento Único", "Mensal", "Trimestral", "Semestral", "Anual"):
        assert nome in html
    assert html.count("Adicionar ao carrinho") == 5


def test_add_e_persistencia_apos_atualizar_a_pagina(cliente):
    post(cliente, "/add", plano_id="trimestral")
    post(cliente, "/add", plano_id="unico")
    # "atualizar a página" = nova requisição com o mesmo cookie
    for _ in range(3):
        html = cliente.get("/carrinho").get_data(as_text=True)
        assert "Trimestral" in html and "Atendimento Único" in html
    assert itens_no_banco(cart_id_de(cliente)) == {"trimestral": 1, "unico": 1}


def test_add_via_fetch_responde_json_sem_redirect(cliente):
    r = cliente.post("/add", data={"_csrf": token(cliente), "plano_id": "trimestral"},
                     headers={"X-Requested-With": "fetch"})
    assert r.status_code == 200 and r.get_json() == {"ok": True, "qtd": 1, "mensagem": "Trimestral adicionado ao carrinho."}
    r = cliente.post("/add", data={"_csrf": token(cliente), "plano_id": "xx"}, headers={"X-Requested-With": "fetch"})
    assert r.status_code == 404 and r.get_json()["ok"] is False


def test_add_repetido_soma_quantidade_e_respeita_o_maximo(cliente):
    for _ in range(12):
        post(cliente, "/add", plano_id="mensal")
    assert itens_no_banco(cart_id_de(cliente)) == {"mensal": 10}


def test_session_guarda_so_o_cart_id_nao_os_itens(cliente):
    post(cliente, "/add", plano_id="anual")
    with cliente.session_transaction() as s:
        assert "cart_id" in s
        assert not any(k in s for k in ("itens", "carrinho", "items", "cart"))


def test_carrinho_de_cada_usuario_e_individual(cliente, outro_cliente):
    post(cliente, "/add", plano_id="anual")
    assert "Seu carrinho está vazio" in outro_cliente.get("/carrinho").get_data(as_text=True)
    assert cart_id_de(cliente) != cart_id_de(outro_cliente)


def test_update_delete_e_esvaziar(cliente):
    post(cliente, "/add", plano_id="mensal")
    post(cliente, "/add", plano_id="anual")
    cid = cart_id_de(cliente)
    post(cliente, "/update", plano_id="mensal", quantidade="3")
    assert itens_no_banco(cid)["mensal"] == 3
    post(cliente, "/update", plano_id="mensal", quantidade="99")
    assert itens_no_banco(cid)["mensal"] == 10
    post(cliente, "/update", plano_id="anual", quantidade="0")
    assert "anual" not in itens_no_banco(cid)
    post(cliente, "/update", plano_id="mensal", quantidade="abc")           # lixo não quebra
    post(cliente, "/update", plano_id="inexistente", quantidade="2")        # não cria item
    assert itens_no_banco(cid) == {"mensal": 10}
    post(cliente, "/delete", plano_id="mensal")
    assert itens_no_banco(cid) == {}
    post(cliente, "/add", plano_id="unico")
    post(cliente, "/esvaziar")
    assert itens_no_banco(cid) == {}


def test_plano_inexistente_nao_entra_no_carrinho(cliente):
    post(cliente, "/add", plano_id="nao-existe")
    assert itens_no_banco(cart_id_de(cliente)) == {}


def test_total_vem_do_banco_em_centavos(cliente):
    post(cliente, "/add", plano_id="unico")        # 249,00
    post(cliente, "/add", plano_id="trimestral")   # 99,00
    assert "R$ 348,00" in cliente.get("/carrinho").get_data(as_text=True)


def test_post_sem_csrf_e_rejeitado(cliente):
    cliente.get("/")
    assert cliente.post("/add", data={"plano_id": "mensal"}).status_code == 400
    assert cliente.post("/add", data={"plano_id": "mensal", "_csrf": "errado"}).status_code == 400


def test_next_externo_nao_vira_open_redirect(cliente):
    r = post(cliente, "/add", plano_id="mensal", next="//evil.example.com")
    assert r.status_code == 302 and "evil" not in r.headers["Location"]


# ─── checkout ─────────────────────────────────────────────────────────────────

def test_checkout_com_carrinho_vazio_volta_para_os_planos(cliente):
    r = cliente.get("/checkout")
    assert r.status_code == 302 and "/#planos" in r.headers["Location"]


def test_checkout_mostra_erros_e_nao_devolve_o_cartao(cliente):
    post(cliente, "/add", plano_id="unico")
    r = post(cliente, "/checkout", nome="Maria", documento="111.111.111-11", email="x",
             cep="123", metodo="cartao", cartao_numero="4111 1111 1111 1112")
    html = r.get_data(as_text=True)
    assert r.status_code == 422
    for msg in ("Informe nome e sobrenome", "CPF ou CNPJ inválido", "E-mail inválido",
                "CEP inválido", "Número de cartão inválido"):
        assert msg in html
    assert "4111 1111 1111 1112" not in html and "41111111111111" not in html


def test_checkout_cidade_fora_da_area_e_recusada(cliente):
    post(cliente, "/add", plano_id="unico")
    r = post(cliente, "/checkout", **checkout_valido(cidade="Rio de Janeiro", uf="RJ"))
    assert r.status_code == 422 and "Ainda não atendemos esta cidade" in r.get_data(as_text=True)


def test_checkout_cartao_gera_pedido_e_esvazia_o_carrinho(cliente):
    post(cliente, "/add", plano_id="unico")
    post(cliente, "/add", plano_id="unico")                    # 2 × 249
    cid = cart_id_de(cliente)
    r = post(cliente, "/checkout", **checkout_valido(parcelas="2"))
    assert r.status_code == 302
    pid = r.headers["Location"].rsplit("/", 1)[1]
    assert itens_no_banco(cid) == {}

    with conexao(app_module.DB_PATH) as conn:
        p = conn.execute("SELECT * FROM pedidos WHERE id = ?", (pid,)).fetchone()
        its = conn.execute("SELECT * FROM itens_pedido WHERE pedido_id = ?", (pid,)).fetchall()
    assert p["total_centavos"] == 49800 and p["parcelas"] == 2
    assert p["complemento"] == "Apto 42, Bloco B" and p["documento"] == "52998224725"
    assert (p["pagamento_bandeira"], p["pagamento_final"], p["status"]) == ("Visa", "1111", "pago_simulado")
    assert [(i["nome"], i["quantidade"], i["preco_centavos"]) for i in its] == [("Atendimento Único", 2, 24900)]
    # nada do cartão além da bandeira e dos 4 últimos dígitos
    todos = " ".join(str(x) for x in tuple(p) + tuple(tuple(i) for i in its))
    assert "4111111111111111" not in todos and "123" not in p["pagamento_final"] and "12/45" not in todos

    html = cliente.get(f"/pedido/{pid}").get_data(as_text=True)
    assert "Pedido registrado" in html and "Visa final 1111" in html and "***.***.***-25" in html
    assert pid in cliente.get("/pedidos").get_data(as_text=True)


def test_pedido_so_e_visivel_para_quem_fez(cliente, outro_cliente):
    post(cliente, "/add", plano_id="unico")
    pid = post(cliente, "/checkout", **checkout_valido()).headers["Location"].rsplit("/", 1)[1]
    assert outro_cliente.get(f"/pedido/{pid}").status_code == 404
    assert pid not in outro_cliente.get("/pedidos").get_data(as_text=True)


def test_cartao_recusado_mantem_o_carrinho_e_nao_cria_pedido(cliente):
    post(cliente, "/add", plano_id="unico")
    r = post(cliente, "/checkout", **checkout_valido(cartao_numero="4000 0000 0000 0002"))
    assert r.status_code == 402 and "recusado" in r.get_data(as_text=True)
    assert itens_no_banco(cart_id_de(cliente)) == {"unico": 1}
    with conexao(app_module.DB_PATH) as conn:
        assert conn.execute("SELECT COUNT(*) FROM pedidos").fetchone()[0] == 0


def test_pix_fica_aguardando_pagamento(cliente):
    post(cliente, "/add", plano_id="mensal")
    pid = post(cliente, "/checkout", **checkout_valido(metodo="pix", cartao_numero="")).headers["Location"].rsplit("/", 1)[1]
    with conexao(app_module.DB_PATH) as conn:
        assert conn.execute("SELECT status FROM pedidos WHERE id = ?", (pid,)).fetchone()[0] == "aguardando_pagamento"


def test_plano_mensal_nao_aceita_parcelamento(cliente):
    post(cliente, "/add", plano_id="mensal")
    r = post(cliente, "/checkout", **checkout_valido(parcelas="3"))
    assert r.status_code == 422 and "parcelas inválido" in r.get_data(as_text=True)


def test_checkout_reaproveita_dados_do_ultimo_pedido(cliente):
    post(cliente, "/add", plano_id="unico")
    post(cliente, "/checkout", **checkout_valido())
    post(cliente, "/add", plano_id="mensal")
    html = cliente.get("/checkout").get_data(as_text=True)
    assert 'value="Maria Silva"' in html and 'value="Avenida Paulista"' in html
    assert "4111" not in html


def test_preco_vem_do_servidor_nao_do_formulario(cliente):
    post(cliente, "/add", plano_id="unico")
    pid = post(cliente, "/checkout", **checkout_valido(total="1", preco="1")).headers["Location"].rsplit("/", 1)[1]
    with conexao(app_module.DB_PATH) as conn:
        assert conn.execute("SELECT total_centavos FROM pedidos WHERE id = ?", (pid,)).fetchone()[0] == 24900


# ─── validações puras ─────────────────────────────────────────────────────────

def test_cpf_cnpj():
    assert v.cpf_valido("529.982.247-25") and not v.cpf_valido("111.111.111-11") and not v.cpf_valido("529.982.247-24")
    assert v.cnpj_valido("11.222.333/0001-81") and not v.cnpj_valido("11.222.333/0001-82")
    assert v.documento_valido("52998224725") and not v.documento_valido("123")


def test_cartao():
    assert v.luhn_ok("4111 1111 1111 1111") and not v.luhn_ok("4111 1111 1111 1112")
    assert v.bandeira("4111111111111111") == "Visa" and v.bandeira("5555555555554444") == "Mastercard"
    assert v.bandeira("378282246310005") == "American Express" and v.bandeira("6362970000457013") == "Elo"
    from datetime import date
    hoje = date(2026, 10, 5)
    assert v.validade_ok("10/26", hoje) and not v.validade_ok("09/26", hoje) and not v.validade_ok("13/30", hoje)
    assert v.cvv_ok("123", "Visa") and not v.cvv_ok("1234", "Visa") and v.cvv_ok("1234", "American Express")


def test_cobertura_rmsp():
    assert v.cidade_atendida("São Paulo", "SP") and v.cidade_atendida("sao paulo", "sp")
    assert v.cidade_atendida("Embu-Guaçu", "SP") and not v.cidade_atendida("Campinas", "SP")
    assert not v.cidade_atendida("São Paulo", "RJ")
    assert len(v.RMSP_CIDADES) == 39
