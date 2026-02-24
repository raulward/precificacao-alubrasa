from __future__ import annotations

from typing import Any, Dict, Tuple

from flask import Flask, jsonify, render_template, request

app = Flask(__name__)

# ─── Alíquotas federais (Lucro Real — regime não cumulativo) ──────────────────
ALIQ_PIS    = 0.0165   # 1,65%
ALIQ_COFINS = 0.076    # 7,60%
ALIQ_IRPJ   = 0.15     # 15%
ALIQ_CSLL   = 0.09     # 9%

# ─── MVAs originais por CEST — Segmento 10 (Materiais de Construção) ─────────
# Fonte: Protocolo ICMS 85/2011 + Convênio ICMS 142/2018, Anexo XI, Segmento 10
# Vigentes para o DF conforme RICMS/DF, Caderno I, Anexo IV, Item 41
MVA_POR_CEST = {
    "10.003.00": 0.41,   # Selantes, silicones, mástiques (NCM 3214.xx)
    "10.005.00": 0.57,   # Perfis/guarnições PVC para construção (NCM 3916.20)
    "10.010.00": 0.53,   # Telhas de plástico / policarbonato (NCM 3921.xx)
    "10.012.00": 0.53,   # Chapas laminadas plástico para construção (NCM 3920.xx)
    "10.058.00": 0.51,   # Parafusos de aço para construção (NCM 7318.xx)
    "10.071.00": 0.38,   # Construções/estruturas de alumínio (NCM 7610.xx)
    "10.073.00": 0.45,   # Outras obras de alumínio para construção (NCM 7616.xx)
    "10.074.00": 0.47,   # Puxadores, maçanetas, guarnições para construção (NCM 8302.41)
    "10.075.00": 0.54,   # Fechaduras e ferrolhos (NCM 8301.xx)
}
MVA_PADRAO = 0.38  # fallback — NCM 7610.xx

# ─── Mapeamento NCM → CEST (para ST no DF) ───────────────────────────────────
# NCMs SEM CEST não estão sujeitos à ST no DF (ex: 7604.xx, 7606.xx como brutos)
NCM_CEST = {
    # Guarnições PVC
    "39162000": "10.005.00",
    # Selantes / silicones
    "32141010": "10.003.00",
    "32149000": "10.003.00",
    # Policarbonato chapas compactas
    "39206100": "10.012.00",
    # Policarbonato alveolar / telhas
    "39219090": "10.010.00",
    "39169090": "10.010.00",
    # Parafusos aço
    "73181400": "10.058.00",
    "73181500": "10.058.00",
    "73181600": "10.058.00",
    # Construções/estruturas de alumínio
    "76101000": "10.071.00",
    "76109000": "10.071.00",
    # Outras obras de alumínio (parafusos alumínio)
    "76161000": "10.073.00",
    # Puxadores / maçanetas / ferragens para construção
    "83024100": "10.074.00",
    # Fechaduras
    "83014000": "10.075.00",
    "83013000": "10.075.00",
    "83015000": "10.075.00",
}

# ─── Tabela ICMS interestadual COMPLETA ──────────────────────────────────────
# Regras: Res. Senado 22/1989 + Res. Senado 13/2012 (importados = 4%)
# Sul/Sudeste (exceto ES) → N/NE/CO/ES = 7%
# Sul/Sudeste (exceto ES) → Sul/Sudeste (exceto ES) = 12%
# ES e N/NE/CO → qualquer destino = 12%
# DF (CO) → qualquer destino = 12%

_SUL_SUDESTE_SEM_ES = {"SP", "RJ", "MG", "PR", "SC", "RS"}
_TODOS_ESTADOS = {
    "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO",
    "MA", "MG", "MS", "MT", "PA", "PB", "PE", "PI", "PR",
    "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO",
}

def _build_matriz_interestadual() -> Dict[str, Dict[str, float]]:
    matriz: Dict[str, Dict[str, float]] = {}
    for origem in _TODOS_ESTADOS:
        matriz[origem] = {}
        for destino in _TODOS_ESTADOS:
            if origem == destino:
                # Operação interna — tratada separadamente
                matriz[origem][destino] = 0.0
            elif origem in _SUL_SUDESTE_SEM_ES and destino in _SUL_SUDESTE_SEM_ES:
                # Sul/Sudeste → Sul/Sudeste (mesmo bloco, exceto ES)
                matriz[origem][destino] = 0.12
            elif origem in _SUL_SUDESTE_SEM_ES:
                # Sul/Sudeste → N/NE/CO/ES = 7%
                matriz[origem][destino] = 0.07
            else:
                # Todo o resto (N, NE, CO, ES como origem) → qualquer = 12%
                matriz[origem][destino] = 0.12
    return matriz

ALIQ_ICMS_INTERESTADUAL = _build_matriz_interestadual()

# ─── Alíquotas internas de ICMS — atualizadas fev/2026 ───────────────────────
# ALTERAÇÕES vs. código original:
#   DF:  0.18 → 0.20  (Lei 7.326/2023, vigente 22/01/2024)
#   AC:  0.17 → 0.19  (Decreto 11.206/2023, vigente 01/04/2023)
#   PA:  0.17 → 0.19  (RICMS/PA, vigente ~2023)
#   RO:  0.17 → 0.195 (Leis 5.629 e 5.634/2023, vigente 12/01/2024)
#   RR:  0.17 → 0.20  (Lei 59/1993 — já era 20%, corrigido)
#   TO:  0.20 → 0.20  (Lei 4.141/2023 — mantido)
#   AL:  0.17 → 0.19  (Lei 5.900/1996 + Lei 6.558/2004 — já era 19%, corrigido)
#   BA:  0.20 → 0.205 (Lei 14.629/2023, vigente 07/02/2024)
#   CE:  0.20 → 0.20  (mantido — Lei 18.305/2023 confirmou 20%)
#   MA:  0.20 → 0.23  (Lei 12.426/2024, vigente 23/02/2025)
#   PB:  0.18 → 0.20  (Lei 12.788/2023, vigente 01/01/2024)
#   PE:  0.20 → 0.205 (Lei 18.305/2023, vigente 01/01/2024)
#   PI:  0.21 → 0.225 (Lei 8.558/2024, vigente 01/04/2025)
#   RN:  0.18 → 0.20  (Lei 11.999/2024, vigente 20/03/2025)
#   GO:  0.17 → 0.19  (Lei 22.460/2023, vigente 01/04/2024)
#   PR:  0.19 → 0.195 (Lei 21.850/2023, vigente 18/03/2024)
#   RJ:  0.22 → 0.20  (base ICMS; carga efetiva é 22% com FECP 2% embutido)
#   SE:  0.19 → 0.19  (mantido — já era 19%)
ALIQ_ICMS_INTERNA = {
    "AC": 0.19,    # Decreto 11.206/2023
    "AL": 0.19,    # Lei 5.900/1996 + FCP — efetiva 20%
    "AM": 0.20,    # LC 19/1997
    "AP": 0.18,    # RICMS/AP
    "BA": 0.205,   # Lei 14.629/2023
    "CE": 0.20,    # Lei 18.305/2023
    "DF": 0.20,    # Lei 7.326/2023 ← CORRIGIDO (era 0.18)
    "ES": 0.17,    # RICMS/ES
    "GO": 0.19,    # Lei 22.460/2023 ← CORRIGIDO (era 0.17)
    "MA": 0.23,    # Lei 12.426/2024 ← CORRIGIDO (era 0.20)
    "MG": 0.18,    # RICMS/MG (FCP 2% separado)
    "MS": 0.17,    # RICMS/MS
    "MT": 0.17,    # RICMS/MT
    "PA": 0.19,    # RICMS/PA ← CORRIGIDO (era 0.17)
    "PB": 0.20,    # Lei 12.788/2023 ← CORRIGIDO (era 0.18)
    "PE": 0.205,   # Lei 18.305/2023 ← CORRIGIDO (era 0.20)
    "PI": 0.225,   # Lei 8.558/2024 ← CORRIGIDO (era 0.21)
    "PR": 0.195,   # Lei 21.850/2023 ← CORRIGIDO (era 0.19)
    "RJ": 0.22,    # Lei 10.253/2023 + FECP 2% embutido ← CORRIGIDO (era 0.22, mantido)
    "RN": 0.20,    # Lei 11.999/2024 ← CORRIGIDO (era 0.18)
    "RO": 0.195,   # Lei 5.629/2023 ← CORRIGIDO (era 0.17)
    "RR": 0.20,    # Lei 59/1993 ← CORRIGIDO (era 0.17)
    "RS": 0.17,    # RICMS/RS
    "SC": 0.17,    # RICMS/SC
    "SE": 0.19,    # RICMS/SE
    "SP": 0.18,    # RICMS/SP
    "TO": 0.20,    # Lei 4.141/2023
}

# ─── Catálogo de NCMs — portfólio completo Alubrasa ──────────────────────────
# Fonte: TIPI 2022 (Decreto 11.158/2022) + ADE RFB 9/2024 + solução de consultas RFB
NCM_CATALOGO = [
    # ── Perfis de alumínio (Capítulo 76) ─────────────────────────────────────
    {"ncm": "76042920", "desc": "Perfis de ligas de alumínio (principal em esquadrias)"},
    {"ncm": "76042100", "desc": "Perfis ocos de ligas de alumínio"},
    {"ncm": "76041021", "desc": "Perfis ocos de alumínio não ligado"},
    {"ncm": "76041029", "desc": "Outros perfis de alumínio não ligado"},
    {"ncm": "76041010", "desc": "Barras de alumínio não ligado"},
    {"ncm": "76042919", "desc": "Outras barras de ligas de alumínio"},
    # ── Chapas de alumínio ────────────────────────────────────────────────────
    {"ncm": "76061290", "desc": "Chapas e tiras de ligas de alumínio — retangulares (principal)"},
    {"ncm": "76061190", "desc": "Chapas e tiras de alumínio não ligado — retangulares"},
    {"ncm": "76069200", "desc": "Chapas e tiras de ligas de alumínio — outras formas"},
    {"ncm": "76069100", "desc": "Chapas e tiras de alumínio não ligado — outras formas"},
    # ── ACM — Painel Composto de Alumínio ─────────────────────────────────────
    {"ncm": "76061290", "desc": "ACM — Painel Composto (chapa ligas de alumínio)"},  # mesmo NCM
    # ── Estruturas e construções de alumínio ──────────────────────────────────
    {"ncm": "76101000", "desc": "Portas, janelas e caixilhos de alumínio (CEST 10.071.00 — ST)"},
    {"ncm": "76109000", "desc": "Construções e partes de alumínio — outros (CEST 10.071.00 — ST)"},
    # ── Guarnições EPDM / borracha ────────────────────────────────────────────
    {"ncm": "40169300", "desc": "Guarnições e juntas de borracha EPDM vulcanizada"},
    {"ncm": "40169990", "desc": "Outras obras de borracha vulcanizada (perfis de vedação)"},
    # ── Guarnições e fitas PVC ────────────────────────────────────────────────
    {"ncm": "39162000", "desc": "Perfis/guarnições de PVC para esquadrias (CEST 10.005.00 — ST)"},
    {"ncm": "39191000", "desc": "Fitas adesivas de plástico em rolos ≤ 20 cm"},
    {"ncm": "39204900", "desc": "Outras chapas/folhas de PVC, não alveolares"},
    # ── Selantes e silicones ──────────────────────────────────────────────────
    {"ncm": "32141010", "desc": "Silicone / selante para esquadrias — mástique (CEST 10.003.00 — ST)"},
    {"ncm": "32149000", "desc": "Outros selantes e indutos para alvenaria (CEST 10.003.00 — ST)"},
    # ── Motores para persianas / automatizadores ──────────────────────────────
    {"ncm": "84289090", "desc": "Automatizador completo de persiana/cortina (IPI 0%)"},
    {"ncm": "85014019", "desc": "Motor tubular CA p/ persiana — até 15 kW (IPI 10%)"},
    {"ncm": "85011019", "desc": "Motor CC p/ persiana — potência ≤ 37,5 W (IPI 10%)"},
    # ── Parafusos e porcas de aço ─────────────────────────────────────────────
    {"ncm": "73181400", "desc": "Parafusos perfurantes (auto-atarraxantes) aço (CEST 10.058.00 — ST)"},
    {"ncm": "73181500", "desc": "Outros parafusos e pinos roscados de aço (CEST 10.058.00 — ST)"},
    {"ncm": "73181600", "desc": "Porcas de ferro ou aço (CEST 10.058.00 — ST)"},
    # ── Parafusos de alumínio ─────────────────────────────────────────────────
    {"ncm": "76161000", "desc": "Parafusos, porcas e rebites de alumínio (CEST 10.073.00 — ST)"},
    # ── Policarbonato ─────────────────────────────────────────────────────────
    {"ncm": "39206100", "desc": "Chapas compactas de policarbonato (CEST 10.012.00 — ST)"},
    {"ncm": "39219090", "desc": "Chapas alveolares de policarbonato (CEST 10.010.00 — ST)"},
    {"ncm": "39169090", "desc": "Telhas/perfis ocos de policarbonato (CEST 10.010.00 — ST)"},
    # ── Puxadores e maçanetas ─────────────────────────────────────────────────
    {"ncm": "83024100", "desc": "Puxadores, maçanetas e ferragens para construções (CEST 10.074.00 — ST)"},
    {"ncm": "83024200", "desc": "Puxadores e ferragens para móveis"},
    # ── Fechaduras ────────────────────────────────────────────────────────────
    {"ncm": "83014000", "desc": "Fechaduras para portas — outras (CEST 10.075.00 — ST)"},
    {"ncm": "83013000", "desc": "Fechaduras para móveis (CEST 10.075.00 — ST)"},
    {"ncm": "83015000", "desc": "Fechos com fechadura (CEST 10.075.00 — ST)"},
]

# Deduplicar por NCM mantendo primeira ocorrência (para exibição no front)
_seen_ncm: set = set()
_catalogo_dedup = []
for _item in NCM_CATALOGO:
    if _item["ncm"] not in _seen_ncm:
        _seen_ncm.add(_item["ncm"])
        _catalogo_dedup.append(_item)
NCM_CATALOGO = _catalogo_dedup

# ─── Alíquotas de IPI por NCM — TIPI 2022 (Decreto 11.158/2022) ──────────────
# Nota: Cap. 76 (alumínio) mantém 5% por proteção ZFM (ADI 7153/STF)
# Cap. 73/83 (ferragens/fechaduras): redução efetiva 10% → 6,5%
# Cap. 39 (plásticos): redução efetiva de 5% → 3,25% (policarbonato sem ZFM)
# Cap. 85 (motores): 10%; automatizadores (8428.90.90) = 0% (BK)
ALIQ_IPI_NCM: Dict[str, float] = {
    # Perfis de alumínio — 5% (ZFM)
    "76042920": 0.05,
    "76042100": 0.05,
    "76041021": 0.05,
    "76041029": 0.05,
    "76041010": 0.05,
    "76042919": 0.05,
    # Chapas de alumínio — 5% (ZFM)
    "76061290": 0.05,
    "76061190": 0.05,
    "76069200": 0.05,
    "76069100": 0.05,
    # Estruturas de alumínio — 5% (ZFM)
    "76101000": 0.05,
    "76109000": 0.05,
    # Guarnições borracha EPDM — 5%
    "40169300": 0.05,
    "40169990": 0.05,
    # Guarnições PVC — 5%
    "39162000": 0.05,
    "39191000": 0.05,
    "39204900": 0.05,
    # Selantes / silicones — 5%
    "32141010": 0.05,
    "32149000": 0.05,
    # Automatizador completo — 0% (Bem de Capital, BK)
    "84289090": 0.00,
    # Motores elétricos — 10%
    "85014019": 0.10,
    "85011019": 0.10,
    # Parafusos aço — 6,5% (redução 35%, sem ZFM)
    "73181400": 0.065,
    "73181500": 0.065,
    "73181600": 0.065,
    # Parafusos alumínio — 5% (ZFM)
    "76161000": 0.05,
    # Policarbonato — 3,25% (redução 35%, sem produção ZFM)
    "39206100": 0.0325,
    "39219090": 0.0325,
    "39169090": 0.0325,
    # Puxadores / ferragens — 6,5% (redução 35%, sem ZFM)
    "83024100": 0.065,
    "83024200": 0.065,
    # Fechaduras — 6,5% (redução 35%, sem ZFM)
    "83014000": 0.065,
    "83013000": 0.065,
    "83015000": 0.065,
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
    """
    Retorna (aliq_icms_entrada, aliq_icms_saida, aliq_icms_interna_destino).
    - Se mesma UF: todas as três são a alíquota interna da UF.
    - Se interestaduais: entrada e saída = alíquota interestadual; interna = alíquota do destino.
    """
    aliq_interna_destino = ALIQ_ICMS_INTERNA[uf_destino]

    if uf_origem == uf_destino:
        return aliq_interna_destino, aliq_interna_destino, aliq_interna_destino

    aliq_interestadual = ALIQ_ICMS_INTERESTADUAL[uf_origem][uf_destino]
    return aliq_interestadual, aliq_interestadual, aliq_interna_destino


def calcular_mva_ajustada(mva_original: float, aliq_inter: float, aliq_interna: float) -> float:
    """
    Fórmula padrão CONFAZ / RICMS-DF art. 321-H:
    MVA_aj = [(1 + MVA_orig) × (1 − ALQ_inter) / (1 − ALQ_intra)] − 1
    """
    if aliq_interna >= 1.0:
        return mva_original
    return ((1 + mva_original) * (1 - aliq_inter) / (1 - aliq_interna)) - 1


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
        custo_bruto          = parse_float(data, "custo_bruto")
        margem_custo_fixo    = parse_float(data, "margem_custo_fixo")
        margem_lucro         = parse_float(data, "margem_lucro")
        tem_st               = bool(data.get("tem_st", False))
        ncm                  = str(data.get("ncm", "")).strip()
        uf_origem            = str(data.get("uf_origem", "")).strip().upper()
        uf_destino           = str(data.get("uf_destino", "")).strip().upper()
    except ValueError as exc:
        return error_response("Payload inválido.", [str(exc)])

    # ── Validações ────────────────────────────────────────────────────────────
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

    # ── Alíquotas de ICMS ─────────────────────────────────────────────────────
    aliq_icms_entrada, aliq_icms_saida, aliq_icms_interna_destino = resolve_icms_aliquotas(
        uf_origem, uf_destino
    )
    tem_difal = uf_origem != uf_destino
    aliq_icms_interestadual = aliq_icms_entrada if tem_difal else aliq_icms_interna_destino

    # ── IPI do NCM selecionado ────────────────────────────────────────────────
    aliq_ipi = ALIQ_IPI_NCM.get(ncm, 0.0)

    # ── CEST e MVA ────────────────────────────────────────────────────────────
    cest = NCM_CEST.get(ncm, None)
    mva_original = MVA_POR_CEST.get(cest, MVA_PADRAO) if cest else MVA_PADRAO

    # MVA ajustada para operações interestaduais (quando o fornecedor é de outro estado)
    if tem_difal:
        mva_ajustada = calcular_mva_ajustada(
            mva_original, aliq_icms_interestadual, aliq_icms_interna_destino
        )
    else:
        mva_ajustada = mva_original

    # ── Passo 1: Créditos de entrada (Lucro Real — não cumulativo) ────────────
    icms_entrada   = custo_bruto * aliq_icms_entrada
    pis_entrada    = custo_bruto * ALIQ_PIS
    cofins_entrada = custo_bruto * ALIQ_COFINS
    custo_liquido  = custo_bruto - icms_entrada - pis_entrada - cofins_entrada

    # ── Passo 2: Margem de custo fixo (% sobre custo BRUTO) ──────────────────
    valor_custo_fixo = custo_bruto * (margem_custo_fixo / 100)
    custo_total      = custo_liquido + valor_custo_fixo

    # ── Passo 3: Preço de venda — método por dentro (correto) ─────────────────
    # PV = custo_total / (1 − ICMS_saída − PIS − COFINS − Lucro%)
    # Se ST=S: ICMS já recolhido pelo substituto, não destaca na saída
    soma_aliquotas = ALIQ_PIS + ALIQ_COFINS + (margem_lucro / 100)
    if not tem_st:
        soma_aliquotas += aliq_icms_saida

    denominador = 1 - soma_aliquotas
    if denominador <= 0:
        return error_response(
            "Combinação de margens/alíquotas inválida.",
            ["A soma das alíquotas por dentro deve resultar em denominador > 0."],
        )

    pv = custo_total / denominador

    # ── Passo 4: Impostos sobre o PV ─────────────────────────────────────────
    if tem_st:
        icms_saida_valor = 0.0
        icms_recolher    = 0.0
    else:
        icms_saida_valor = pv * aliq_icms_saida
        icms_recolher    = icms_saida_valor - icms_entrada

    pis_saida_valor    = pv * ALIQ_PIS
    cofins_saida_valor = pv * ALIQ_COFINS
    pis_recolher       = pis_saida_valor    - pis_entrada
    cofins_recolher    = cofins_saida_valor - cofins_entrada

    # ── Passo 5: IRPJ e CSLL (sobre lucro bruto — Lucro Real) ────────────────
    lucro_bruto  = pv * (margem_lucro / 100)
    irpj         = lucro_bruto * ALIQ_IRPJ
    csll         = lucro_bruto * ALIQ_CSLL
    lucro_liquido = lucro_bruto - irpj - csll

    # ── Passo 6: ICMS-ST (quando ST = S) ─────────────────────────────────────
    # BC-ST = custo_bruto × (1 + MVA_ajustada)
    # ICMS-ST recolher = BC-ST × aliq_interna_destino − ICMS entrada
    if tem_st:
        bc_st           = custo_bruto * (1 + mva_ajustada)
        icms_st_total   = bc_st * aliq_icms_interna_destino
        icms_st_recolher = icms_st_total - icms_entrada
    else:
        bc_st            = 0.0
        icms_st_total    = 0.0
        icms_st_recolher = 0.0

    # ── Passo 7: DIFAL — EC 87/2015 (50/50 a partir de 2019) ─────────────────
    # DIFAL = PV × (aliq_interna_destino − aliq_interestadual)
    if tem_difal:
        difal              = pv * (aliq_icms_interna_destino - aliq_icms_interestadual)
        difal_remetente    = difal / 2
        difal_destinatario = difal / 2
    else:
        difal = difal_remetente = difal_destinatario = 0.0

    # ── Resposta ──────────────────────────────────────────────────────────────
    response = {
        # Entradas
        "custo_bruto":          round2(custo_bruto),
        # Créditos entrada
        "icms_entrada":         round2(icms_entrada),
        "pis_entrada":          round2(pis_entrada),
        "cofins_entrada":       round2(cofins_entrada),
        "custo_liquido":        round2(custo_liquido),
        # Custo fixo
        "valor_custo_fixo":     round2(valor_custo_fixo),
        "custo_total":          round2(custo_total),
        # Preço de venda
        "pv":                   round2(pv),
        # Impostos saída
        "icms_saida_valor":     round2(icms_saida_valor),
        "icms_recolher":        round2(icms_recolher),
        "pis_saida_valor":      round2(pis_saida_valor),
        "cofins_saida_valor":   round2(cofins_saida_valor),
        "pis_recolher":         round2(pis_recolher),
        "cofins_recolher":      round2(cofins_recolher),
        # Resultado
        "lucro_bruto":          round2(lucro_bruto),
        "lucro_percentual":     round2(margem_lucro),
        "irpj":                 round2(irpj),
        "csll":                 round2(csll),
        "lucro_liquido":        round2(lucro_liquido),
        # ST
        "icms_st_recolher":     round2(icms_st_recolher),
        "bc_st":                round2(bc_st),
        "icms_st_total":        round2(icms_st_total),
        "mva_original":         round2(mva_original * 100),
        "mva_ajustada":         round2(mva_ajustada * 100),
        "cest":                 cest or "N/A",
        # DIFAL
        "difal":                round2(difal),
        "difal_remetente":      round2(difal_remetente),
        "difal_destinatario":   round2(difal_destinatario),
        # Flags
        "tem_st":               tem_st,
        "tem_difal":            tem_difal,
        "ncm":                  ncm,
        # Alíquotas de referência (para memória de cálculo)
        "aliq_ipi_referencia":           round2(aliq_ipi * 100),
        "aliq_icms_entrada":             round2(aliq_icms_entrada * 100),
        "aliq_icms_saida":               round2(aliq_icms_saida * 100),
        "aliq_icms_interestadual":       round2(aliq_icms_interestadual * 100),
        "aliq_icms_interna_destino":     round2(aliq_icms_interna_destino * 100),
        "aliq_pis_saida":                round2(ALIQ_PIS * 100),
        "aliq_cofins_saida":             round2(ALIQ_COFINS * 100),
    }

    return jsonify(response)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
