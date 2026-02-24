from __future__ import annotations

from typing import Any, Dict, Tuple

from flask import Flask, jsonify, render_template, request

app = Flask(__name__)

ALIQ_PIS = 0.0165
ALIQ_COFINS = 0.076
ALIQ_IRPJ = 0.15
ALIQ_CSLL = 0.09
MVA_PADRAO = 0.2571

ALIQ_ICMS_INTERESTADUAL = {
    # Origem SP -> destinos
    "SP": {
        "AC": 0.07,
        "AL": 0.07,
        "AM": 0.07,
        "AP": 0.07,
        "BA": 0.07,
        "CE": 0.07,
        "DF": 0.07,
        "ES": 0.07,
        "GO": 0.07,
        "MA": 0.07,
        "MS": 0.07,
        "MT": 0.07,
        "PA": 0.07,
        "PB": 0.07,
        "PE": 0.07,
        "PI": 0.07,
        "RN": 0.07,
        "RO": 0.07,
        "RR": 0.07,
        "SE": 0.07,
        "TO": 0.07,
        "MG": 0.12,
        "PR": 0.12,
        "RJ": 0.12,
        "RS": 0.12,
        "SC": 0.12,
        "SP": 0.12,
    },
}

ALIQ_ICMS_INTERNA = {
    "AC": 0.17,
    "AL": 0.17,
    "AM": 0.20,
    "AP": 0.18,
    "BA": 0.20,
    "CE": 0.20,
    "DF": 0.18,
    "ES": 0.17,
    "GO": 0.17,
    "MA": 0.20,
    "MG": 0.18,
    "MS": 0.17,
    "MT": 0.17,
    "PA": 0.17,
    "PB": 0.18,
    "PE": 0.20,
    "PI": 0.21,
    "PR": 0.19,
    "RJ": 0.22,
    "RN": 0.18,
    "RO": 0.17,
    "RR": 0.17,
    "RS": 0.17,
    "SC": 0.17,
    "SE": 0.19,
    "SP": 0.18,
    "TO": 0.20,
}

NCM_CATALOGO = [
    # Perfis / barras / extrudados
    {"ncm": "76042100", "desc": "Perfis de alumínio (ligas) - perfis ocos"},
    {"ncm": "76042900", "desc": "Barras e perfis de alumínio (ligas) - outros"},
    {"ncm": "76041021", "desc": "Perfis de alumínio não ligado - ocos"},
    {"ncm": "76041029", "desc": "Perfis de alumínio não ligado - outros"},
    # Chapas / bobinas / laminados
    {"ncm": "76061190", "desc": "Chapas e tiras de alumínio - não ligado - outras"},
    {"ncm": "76061290", "desc": "Chapas e tiras de alumínio - ligas - outras"},
    {"ncm": "76069200", "desc": "Chapas e tiras de alumínio - ligas - outras (variações)"},
    {"ncm": "76071990", "desc": "Folhas de alumínio - outras"},
    # Obras/estruturas de alumínio
    {"ncm": "76101000", "desc": "Portas, janelas e seus caixilhos, de alumínio"},
    {"ncm": "76109000", "desc": "Construções e suas partes, de alumínio - outros"},
    # Acessórios comuns em esquadrias
    {"ncm": "73181500", "desc": "Parafusos e pernos, de ferro ou aço (outros)"},
    {"ncm": "83024100", "desc": "Acessórios e guarnições para construções (metais comuns)"},
    {"ncm": "39259090", "desc": "Artefatos de plástico para construção - outros"},
]

ALIQ_IPI_NCM = {
    "76042100": 0.00,
    "76042900": 0.00,
    "76041021": 0.00,
    "76041029": 0.00,
    "76061190": 0.0325,
    "76109000": 0.00,
    "73181500": 0.00,
    "83024100": 0.00,
    "39259090": 0.00,
}

UF_LISTA = sorted(ALIQ_ICMS_INTERNA.keys())
NCM_VALIDOS = {item["ncm"] for item in NCM_CATALOGO}


def round2(value: float) -> float:
    return round(float(value) + 1e-9, 2)


def parse_float(data: Dict[str, Any], key: str) -> float:
    value = data.get(key, None)
    if value is None:
        raise ValueError(f"Campo obrigatório ausente: {key}")
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Campo inválido para número: {key}") from exc


def resolve_icms_aliquotas(uf_origem: str, uf_destino: str) -> Tuple[float, float, float]:
    aliq_interna_destino = ALIQ_ICMS_INTERNA[uf_destino]
    if uf_origem == uf_destino:
        return aliq_interna_destino, aliq_interna_destino, aliq_interna_destino

    if uf_origem not in ALIQ_ICMS_INTERESTADUAL:
        raise ValueError(
            f"Matriz de ICMS interestadual não cadastrada para origem {uf_origem}. "
            "Expanda ALIQ_ICMS_INTERESTADUAL para continuar."
        )

    mapa_origem = ALIQ_ICMS_INTERESTADUAL[uf_origem]
    if uf_destino not in mapa_origem:
        raise ValueError(
            f"Matriz de ICMS interestadual sem destino {uf_destino} para origem {uf_origem}. "
            "Expanda ALIQ_ICMS_INTERESTADUAL para continuar."
        )

    aliq_interestadual = mapa_origem[uf_destino]
    return aliq_interestadual, aliq_interestadual, aliq_interna_destino


def error_response(message: str, details: list[str] | None = None, status: int = 400):
    return jsonify({"error": message, "details": details or []}), status


@app.route("/")
def index():
    return render_template("index.html", ncm_catalogo=NCM_CATALOGO, uf_lista=UF_LISTA)


@app.route("/calcular", methods=["POST"])
def calcular():
    data = request.get_json(silent=True) or {}
    details: list[str] = []

    try:
        custo_bruto = parse_float(data, "custo_bruto")
        margem_custo_fixo = parse_float(data, "margem_custo_fixo")
        margem_lucro = parse_float(data, "margem_lucro")
        mva = float(data.get("mva", MVA_PADRAO))
        tem_st = bool(data.get("tem_st", False))
        ncm = str(data.get("ncm", "")).strip()
        uf_origem = str(data.get("uf_origem", "")).strip().upper()
        uf_destino = str(data.get("uf_destino", "")).strip().upper()
    except ValueError as exc:
        return error_response("Payload inválido.", [str(exc)])

    if custo_bruto <= 0:
        details.append("custo_bruto deve ser maior que 0.")

    if not (0 <= margem_custo_fixo <= 99):
        details.append("margem_custo_fixo deve estar entre 0 e 99.")

    if not (0 <= margem_lucro <= 99):
        details.append("margem_lucro deve estar entre 0 e 99.")

    if uf_origem not in ALIQ_ICMS_INTERNA:
        details.append(f"UF de origem inválida: {uf_origem}.")

    if uf_destino not in ALIQ_ICMS_INTERNA:
        details.append(f"UF de destino inválida: {uf_destino}.")

    if ncm not in NCM_VALIDOS:
        details.append(f"NCM inválido: {ncm}.")

    if details:
        return error_response("Falha na validação dos dados.", details)

    try:
        aliq_icms_entrada, aliq_icms_saida, aliq_icms_interna_destino = resolve_icms_aliquotas(
            uf_origem, uf_destino
        )
    except ValueError as exc:
        return error_response("Falha na definição de alíquotas de ICMS.", [str(exc)])

    tem_difal = uf_origem != uf_destino
    aliq_icms_interestadual = (
        aliq_icms_entrada if tem_difal else aliq_icms_interna_destino
    )

    icms_entrada = custo_bruto * aliq_icms_entrada
    pis_entrada = custo_bruto * ALIQ_PIS
    cofins_entrada = custo_bruto * ALIQ_COFINS
    custo_liquido = custo_bruto - icms_entrada - pis_entrada - cofins_entrada

    valor_custo_fixo = custo_bruto * (margem_custo_fixo / 100)
    custo_total = custo_liquido + valor_custo_fixo

    soma_aliquotas = ALIQ_PIS + ALIQ_COFINS + (margem_lucro / 100)
    if not tem_st:
        soma_aliquotas += aliq_icms_saida

    denominador = 1 - soma_aliquotas
    if denominador <= 0:
        return error_response(
            "Combinação de margens/alíquotas inválida.",
            ["A soma das alíquotas por dentro deve resultar em denominador maior que zero."],
        )

    pv = custo_total / denominador

    if tem_st:
        icms_saida_valor = 0.0
        icms_recolher = 0.0
    else:
        icms_saida_valor = pv * aliq_icms_saida
        icms_recolher = icms_saida_valor - icms_entrada

    pis_saida_valor = pv * ALIQ_PIS
    cofins_saida_valor = pv * ALIQ_COFINS
    pis_recolher = pis_saida_valor - pis_entrada
    cofins_recolher = cofins_saida_valor - cofins_entrada

    lucro_bruto = pv * (margem_lucro / 100)
    irpj = lucro_bruto * ALIQ_IRPJ
    csll = lucro_bruto * ALIQ_CSLL
    lucro_liquido = lucro_bruto - irpj - csll

    if tem_st:
        bc_st = custo_bruto * (1 + mva)
        icms_st_total = bc_st * aliq_icms_interna_destino
        icms_st_recolher = icms_st_total - icms_entrada
    else:
        bc_st = 0.0
        icms_st_total = 0.0
        icms_st_recolher = 0.0

    if tem_difal:
        difal = pv * (aliq_icms_interna_destino - aliq_icms_interestadual)
        difal_remetente = difal / 2
        difal_destinatario = difal / 2
    else:
        difal = 0.0
        difal_remetente = 0.0
        difal_destinatario = 0.0

    aliq_ipi_referencia = ALIQ_IPI_NCM.get(ncm, 0.0)

    response = {
        "custo_bruto": round2(custo_bruto),
        "icms_entrada": round2(icms_entrada),
        "pis_entrada": round2(pis_entrada),
        "cofins_entrada": round2(cofins_entrada),
        "custo_liquido": round2(custo_liquido),
        "valor_custo_fixo": round2(valor_custo_fixo),
        "custo_total": round2(custo_total),
        "pv": round2(pv),
        "icms_saida_valor": round2(icms_saida_valor),
        "icms_recolher": round2(icms_recolher),
        "pis_saida_valor": round2(pis_saida_valor),
        "cofins_saida_valor": round2(cofins_saida_valor),
        "pis_recolher": round2(pis_recolher),
        "cofins_recolher": round2(cofins_recolher),
        "lucro_bruto": round2(lucro_bruto),
        "lucro_percentual": round2(margem_lucro),
        "irpj": round2(irpj),
        "csll": round2(csll),
        "lucro_liquido": round2(lucro_liquido),
        "icms_st_recolher": round2(icms_st_recolher),
        "bc_st": round2(bc_st),
        "icms_st_total": round2(icms_st_total),
        "difal": round2(difal),
        "difal_remetente": round2(difal_remetente),
        "difal_destinatario": round2(difal_destinatario),
        "tem_st": tem_st,
        "tem_difal": tem_difal,
        "ncm": ncm,
        "aliq_ipi_referencia": round2(aliq_ipi_referencia * 100),
        "aliq_icms_entrada": round2(aliq_icms_entrada * 100),
        "aliq_icms_saida": round2(aliq_icms_saida * 100),
        "aliq_icms_interestadual": round2(aliq_icms_interestadual * 100),
        "aliq_icms_interna_destino": round2(aliq_icms_interna_destino * 100),
        "aliq_pis_saida": round2(ALIQ_PIS * 100),
        "aliq_cofins_saida": round2(ALIQ_COFINS * 100),
        "mva": round2(mva * 100),
    }

    return jsonify(response)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
