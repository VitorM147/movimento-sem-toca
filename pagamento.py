"""
pagamento.py — Ponto ÚNICO de integração com o meio de pagamento.

>>> ESTA VERSÃO É UMA SIMULAÇÃO. Nenhuma cobrança real é feita. <<<

Para cobrar de verdade, troque o corpo de `processar_pagamento` pela chamada ao
gateway escolhido (Mercado Pago, Pagar.me, Stripe...). Boas práticas:
  * o cartão deve ser tokenizado NO NAVEGADOR pelo SDK do gateway; o servidor
    recebe só o token (assim o número do cartão nunca passa pelo seu servidor);
  * planos recorrentes usam a assinatura/recorrência do gateway;
  * confirme o status final por webhook, não só pela resposta síncrona.

Cartão de teste que simula recusa: 4000 0000 0000 0002 (passa no Luhn).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ResultadoPagamento:
    aprovado: bool
    status: str          # pago_simulado | aguardando_pagamento | recusado
    mensagem: str = ""


def processar_pagamento(metodo: str, total_centavos: int, numero_cartao: str = "") -> ResultadoPagamento:
    if metodo == "pix":
        # Pix real: gerar cobrança (QR/copia-e-cola) no gateway e aguardar webhook.
        return ResultadoPagamento(True, "aguardando_pagamento")
    if numero_cartao.endswith("0002"):
        return ResultadoPagamento(False, "recusado",
                                  "Pagamento recusado pelo emissor (simulação). Tente outro cartão ou use Pix.")
    return ResultadoPagamento(True, "pago_simulado")
