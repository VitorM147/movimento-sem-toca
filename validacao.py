"""
validacao.py — Validações puras (sem Flask, sem banco): fáceis de testar.
O servidor é a fonte da verdade; o JavaScript do navegador é só conveniência.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date

# 39 municípios da Região Metropolitana de São Paulo
RMSP_CIDADES = [
    "Arujá", "Barueri", "Biritiba Mirim", "Caieiras", "Cajamar", "Carapicuíba",
    "Cotia", "Diadema", "Embu das Artes", "Embu-Guaçu", "Ferraz de Vasconcelos",
    "Francisco Morato", "Franco da Rocha", "Guararema", "Guarulhos",
    "Itapecerica da Serra", "Itapevi", "Itaquaquecetuba", "Jandira", "Juquitiba",
    "Mairiporã", "Mauá", "Mogi das Cruzes", "Osasco", "Pirapora do Bom Jesus",
    "Poá", "Ribeirão Pires", "Rio Grande da Serra", "Salesópolis", "Santa Isabel",
    "Santana de Parnaíba", "Santo André", "São Bernardo do Campo",
    "São Caetano do Sul", "São Lourenço da Serra", "São Paulo", "Suzano",
    "Taboão da Serra", "Vargem Grande Paulista",
]


def normalizar(texto: str) -> str:
    """minúsculas, sem acento, hífen vira espaço."""
    t = unicodedata.normalize("NFD", texto or "")
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", t.lower().replace("-", " ")).strip()


_RMSP_NORM = {normalizar(c) for c in RMSP_CIDADES}


def cidade_atendida(cidade: str, uf: str) -> bool:
    return (uf or "").upper() == "SP" and normalizar(cidade) in _RMSP_NORM


def so_digitos(texto: str) -> str:
    return re.sub(r"\D", "", texto or "")


def cpf_valido(valor: str) -> bool:
    c = so_digitos(valor)
    if len(c) != 11 or len(set(c)) == 1:
        return False
    for t in (9, 10):
        soma = sum(int(c[i]) * (t + 1 - i) for i in range(t))
        if (soma * 10) % 11 % 10 != int(c[t]):
            return False
    return True


def cnpj_valido(valor: str) -> bool:
    c = so_digitos(valor)
    if len(c) != 14 or len(set(c)) == 1:
        return False

    def dv(base: str) -> int:
        pesos = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2][-len(base):]
        r = sum(int(d) * p for d, p in zip(base, pesos)) % 11
        return 0 if r < 2 else 11 - r

    return dv(c[:12]) == int(c[12]) and dv(c[:13]) == int(c[13])


def documento_valido(valor: str) -> bool:
    d = so_digitos(valor)
    return cpf_valido(d) if len(d) == 11 else cnpj_valido(d) if len(d) == 14 else False


def email_valido(valor: str) -> bool:
    return bool(re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]{2,}", valor or "")) and len(valor) <= 120


def luhn_ok(numero: str) -> bool:
    n = so_digitos(numero)
    if not 13 <= len(n) <= 19:
        return False
    soma, alt = 0, False
    for ch in reversed(n):
        d = int(ch)
        if alt:
            d = d * 2 - 9 if d > 4 else d * 2
        soma += d
        alt = not alt
    return soma % 10 == 0


def bandeira(numero: str) -> str:
    n = so_digitos(numero)
    if re.match(r"^(4011|4312|4389|4514|4576|5041|5066|5067|509|6277|6362|6363|650|6516|6550)", n):
        return "Elo"
    if n.startswith("4"):
        return "Visa"
    if re.match(r"^(5[1-5]|222[1-9]|22[3-9]|2[3-6]|27[01]|2720)", n):
        return "Mastercard"
    if re.match(r"^3[47]", n):
        return "American Express"
    return "Cartão"


def validade_ok(mm_aa: str, hoje: date | None = None) -> bool:
    """O cartão vale até o ÚLTIMO dia do mês informado."""
    m = re.fullmatch(r"(\d{2})/(\d{2})", (mm_aa or "").strip())
    if not m:
        return False
    mes, ano = int(m.group(1)), 2000 + int(m.group(2))
    if not 1 <= mes <= 12:
        return False
    hoje = hoje or date.today()
    return (ano, mes) >= (hoje.year, hoje.month)


def cvv_ok(cvv: str, band: str) -> bool:
    d = so_digitos(cvv)
    return len(d) == (4 if band == "American Express" else 3) and d == (cvv or "").strip()


def nome_completo_ok(nome: str) -> bool:
    partes = (nome or "").split()
    return len(partes) >= 2 and len(nome) <= 120


def parse_preco(texto: str) -> int | None:
    """'129,90' | '1.299,90' | '129.90' | '129' -> centavos (int). Inválido -> None."""
    t = (texto or "").strip().replace("R$", "").replace(" ", "")
    if not t or not re.fullmatch(r"[\d.,]+", t):
        return None
    if "," in t:                       # pt-BR: ponto = milhar, vírgula = decimal
        t = t.replace(".", "").replace(",", ".")
    elif t.count(".") == 1 and len(t.split(".")[1]) <= 2:
        pass                           # 129.90
    else:
        t = t.replace(".", "")         # 1.299 -> 1299
    if not re.fullmatch(r"\d+(\.\d{1,2})?", t):
        return None
    inteiro, _, dec = t.partition(".")
    return int(inteiro) * 100 + int((dec + "00")[:2])


def slug(texto: str) -> str:
    """'Plano Bimestral Pró' -> 'plano-bimestral-pro' (só a-z, 0-9 e hífen)."""
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")[:40]
