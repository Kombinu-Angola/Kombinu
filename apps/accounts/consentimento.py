"""
Consentimento e idade no registo (K3). Regra num só sítio: mudar o limite de
idade é mudar `IDADE_LIMITE_CONSENTIMENTO`.

C-K6: quem está abaixo do limite só cria conta se declarar que o encarregado
de educação autoriza; a declaração fica gravada com a data e o estado passa a
`declarado`. O fluxo de pedir a autorização directamente ao encarregado (link,
token) ainda não existe.
"""

from django.utils import timezone

# Termos de utilização em vigor (versão 3.0, de 12 Nov 2026).
TERMOS_VERSAO_ACTUAL = "3.0"

ANO_MINIMO_NASCIMENTO = 1900

# Idade calculada só pelo ano: ano actual - ano de nascimento. Abaixo deste
# limite, o consentimento do encarregado fica `pendente`.
IDADE_LIMITE_CONSENTIMENTO = 18

NAO_NECESSARIO = "nao_necessario"
PENDENTE = "pendente"
CONCEDIDO = "concedido"
DECLARADO = "declarado"
CONSENTIMENTO_CHOICES = (
    (NAO_NECESSARIO, "Não necessário"),
    (PENDENTE, "Pendente"),
    (CONCEDIDO, "Concedido"),
    (DECLARADO, "Declarado pelo próprio"),
)

AUTORIZACAO_EM_FALTA = (
    "Para criar conta com menos de {limite} anos, confirma que o teu "
    "encarregado de educação autoriza."
)


def ano_actual():
    """Ano corrente na hora local (Africa/Luanda)."""
    return timezone.localdate().year


def idade_por_ano(ano_nascimento, ano=None):
    return (ano or ano_actual()) - ano_nascimento


def precisa_autorizacao(ano_nascimento, ano=None):
    """Abaixo do limite de idade, o registo exige a declaração do encarregado."""
    return idade_por_ano(ano_nascimento, ano) < IDADE_LIMITE_CONSENTIMENTO


def mensagem_autorizacao_em_falta():
    return AUTORIZACAO_EM_FALTA.format(limite=IDADE_LIMITE_CONSENTIMENTO)


def estado_consentimento(ano_nascimento, ano=None):
    """
    Estado gravado no registo. Abaixo do limite, o registo só passa com a
    declaração do encarregado, por isso o estado é `declarado`; a partir do
    limite, `nao_necessario`. O `pendente` fica só nas contas anteriores ao
    C-K6.
    """
    if precisa_autorizacao(ano_nascimento, ano):
        return DECLARADO
    return NAO_NECESSARIO
