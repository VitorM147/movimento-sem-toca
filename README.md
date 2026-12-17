# Movimento Sem Toca — landing + carrinho + checkout (Flask + SQLite)

Site da empresa de controle de pragas, com **carrinho individual que não se perde ao atualizar a página** e checkout completo (dados, endereço + complemento, cartão ou Pix, comprovante).
A arquitetura segue o exemplo `carrinho-flask` (USJT 2026-2): a `session` guarda **só o `cart_id`**; os itens ficam no SQLite.

## Como rodar

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
flask --app app run --debug
# http://127.0.0.1:5000/
```

Testes: `python -m pytest -q` (24 testes: carrinho por sessão, isolamento entre usuários, CSRF, validações, pedido).

## Como o carrinho funciona (igual ao exemplo)

| Exemplo (carrinho-flask) | Aqui |
|---|---|
| `get_cart_id()` guarda um UUID na session | igual — cookie válido por 1 ano, então fechar o navegador não perde o carrinho |
| tabela `itens_carrinho (cart_id, produto_id, quantidade)` | `itens_carrinho (cart_id, plano_id, quantidade)` |
| `produtos` | `planos` (os 5 planos do site) |
| `JOIN` + `SUM(preco * quantidade)` no SQL | igual: preço e total **sempre vêm do banco**, nunca do formulário |
| rotas `/add`, `/carrinho`, `/update`, `/delete`, `/esvaziar` | todas implementadas |
| POST → `redirect` (PRG), `flash()` | igual. No site, `/add` também responde JSON quando chamado por `fetch`, para não recarregar a página |
| queries parametrizadas com `?` | igual |

Cada navegador tem o seu `cart_id`, portanto cada visitante tem o seu carrinho. Detalhe: **o carrinho é por navegador**. Para o mesmo carrinho no celular e no computador é preciso login (próximo passo).

Diferenças deliberadas em relação ao exemplo: dinheiro em **centavos inteiros** (não `float`); `conexao()` fecha a conexão; token **CSRF** em todo POST; quantidade máxima 10 por item.

## Fluxo de compra

`/` (planos) → **Adicionar ao carrinho** → `/carrinho` (+ / − / excluir / esvaziar) → `/checkout` → `/pedido/<id>` (comprovante) → `/pedidos` (histórico do navegador).

O checkout pede nome, CPF/CNPJ, WhatsApp, e-mail, CEP (preenche rua/bairro/cidade via ViaCEP), número, **complemento**, referência, data/período preferidos e a forma de pagamento. **Tudo é validado de novo no servidor** (CPF/CNPJ, e-mail, CEP, cidade atendida na Região Metropolitana de SP, cartão pelo algoritmo de Luhn, validade, CVV, parcelas). Os dados do último pedido são reaproveitados no próximo checkout.

O pedido grava uma "foto" dos itens (nome e preço na hora da compra), então mudar um preço depois não altera pedidos antigos. Um pedido só é visível para o navegador que o fez.

## O que é SIMULAÇÃO nesta versão

- **Pagamento** (`pagamento.py`): nenhuma cobrança real. Cartão aprova, exceto `4000 0000 0000 0002` (simula recusa). Pix fica "aguardando pagamento".
- **Nota fiscal**: o comprovante é de demonstração. A NFS-e oficial exige integração com a Prefeitura (por exemplo Focus NFe, eNotas ou NFE.io) e o campo `pedidos.nfse_status` já está pronto para isso.
- **Cartão**: só bandeira e 4 últimos dígitos são gravados; número, validade e CVV nunca vão para o banco nem para o log.

## Antes de publicar

1. **Gateway de pagamento** (Mercado Pago, Pagar.me, Stripe): trocar o corpo de `processar_pagamento()`. O cartão deve ser tokenizado **no navegador** pelo SDK do gateway, para o número nunca passar pelo seu servidor. Planos mensais precisam da recorrência/assinatura do gateway e confirmação por webhook.
2. **HTTPS** e variáveis de ambiente: `SECRET_KEY` (obrigatória em produção), `COOKIE_SECURE=1`, `WHATSAPP_NUMBER`, `EMPRESA_CNPJ`, `DB_PATH`.
3. Servir com `gunicorn app:app` (não use `--debug` em produção) e fazer backup do `loja.db`.
4. Preencher em `app.py` (`EMPRESA`): razão social, telefone, e-mail e Responsável Técnico.
5. Trocar as fotos do Unsplash por fotos reais da equipe e do trabalho.
6. Confirmar o texto de conformidade da página com a norma vigente da ANVISA para empresas de controle de pragas (a RDC 622/2022 substituiu a RDC 18/2000).
7. Regra de cobrança dos planos: hoje o total do carrinho é a **primeira cobrança** (mensalidade, ou valor único). Ajuste no `SEED` de `db.py` se a regra do negócio for outra.

## Estrutura

```
app.py          rotas, sessão/CSRF, regras do checkout
db.py           schema SQLite + catálogo de planos (SEED)
validacao.py    CPF/CNPJ, Luhn, validade, cobertura RMSP (funções puras)
pagamento.py    ponto único de integração com o gateway (simulado)
templates/      base, index (landing), carrinho, checkout, pedido, pedidos, erro
static/         css/site.css · js/site.js, landing.js, checkout.js
tests/          pytest
```

## Área administrativa — cadastrar itens

Acesse **`/admin`** (ex.: http://127.0.0.1:5000/admin).

* **Senha:** defina `ADMIN_PASSWORD` no ambiente. Sem ela, na 1ª execução o app gera uma senha
  aleatória, grava em `.admin_password` e a mostra no console. **Em produção, sempre defina `ADMIN_PASSWORD`.**
* **Cadastrar:** nome, descrição, preço (`129,90` ou `1.299,90`), benefícios (um por linha), cobrança
  mensal (sim/não), "Mais escolhido" (só um por vez), ordem e visibilidade. O item aparece na hora no site.
* **Editar:** pedidos antigos mantêm nome/preço da época da compra.
* **Ocultar/Mostrar:** some do site e é removido dos carrinhos (o cliente é avisado).
* **Excluir:** só itens nunca vendidos; vendidos devem ser apenas ocultados.
* O catálogo inicial (5 planos) é gravado **uma única vez** (`PRAGMA user_version`); reiniciar o
  servidor não desfaz o que você cadastrou. Bancos antigos recebem a coluna `ativo` automaticamente.
* Proteções: CSRF em todo POST, bloqueio após 5 senhas erradas (15 min), `no-store` + `noindex`.
  O limitador é em memória (1 processo); com vários workers, use um limitador compartilhado (ex.: Redis).
