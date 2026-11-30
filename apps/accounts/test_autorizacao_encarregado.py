"""C-K6: declaração de autorização do encarregado no registo de menores."""

from django.core.cache import cache
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.consentimento import (
    DECLARADO,
    IDADE_LIMITE_CONSENTIMENTO,
    NAO_NECESSARIO,
    PENDENTE,
    ano_actual,
)
from apps.accounts.models import CustomUser

PASSWORD = "Registo-Valido-2026"
MENSAGEM = (
    f"Para criar conta com menos de {IDADE_LIMITE_CONSENTIMENTO} anos, confirma "
    "que o teu encarregado de educação autoriza."
)
ANO_MENOR = ano_actual() - (IDADE_LIMITE_CONSENTIMENTO - 1)
ANO_NO_LIMITE = ano_actual() - IDADE_LIMITE_CONSENTIMENTO


class RegistoBase(APITestCase):
    def setUp(self):
        cache.clear()

    def register(self, email="pessoa@example.com", **extra):
        data = {
            "email": email,
            "password": PASSWORD,
            "ano_nascimento": ano_actual() - 30,
            "aceita_termos": True,
        }
        data.update(extra)
        return self.client.post(reverse("auth_register"), data, format="json")

    def assert_refused(self, response):
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(str(response.data["autorizacao_encarregado"][0]), MENSAGEM)
        self.assertFalse(CustomUser.objects.exists())

    def created(self, response):
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        return CustomUser.objects.get(pk=response.data["user_id"])


class AutorizacaoEncarregadoTests(RegistoBase):
    def test_minor_without_declaration_is_400(self):
        self.assert_refused(self.register(ano_nascimento=ANO_MENOR))

    def test_minor_with_false_is_400(self):
        self.assert_refused(
            self.register(ano_nascimento=ANO_MENOR, autorizacao_encarregado=False)
        )

    def test_minor_with_declaration_is_created_and_recorded(self):
        user = self.created(
            self.register(ano_nascimento=ANO_MENOR, autorizacao_encarregado=True)
        )
        self.assertEqual(user.consentimento_encarregado, DECLARADO)
        self.assertIsNotNone(user.autorizacao_encarregado_em)

    def test_adult_without_field_is_not_needed(self):
        user = self.created(self.register())
        self.assertEqual(user.consentimento_encarregado, NAO_NECESSARIO)
        self.assertIsNone(user.autorizacao_encarregado_em)

    def test_at_the_age_limit_does_not_need_the_declaration(self):
        user = self.created(self.register(ano_nascimento=ANO_NO_LIMITE))
        self.assertEqual(user.consentimento_encarregado, NAO_NECESSARIO)

    def test_adult_declaration_is_ignored(self):
        user = self.created(self.register(autorizacao_encarregado=True))
        self.assertEqual(user.consentimento_encarregado, NAO_NECESSARIO)
        self.assertIsNone(user.autorizacao_encarregado_em)

    def test_invalid_value_is_400(self):
        r = self.register(ano_nascimento=ANO_MENOR, autorizacao_encarregado="talvez")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            str(r.data["autorizacao_encarregado"][0]),
            "`autorizacao_encarregado` tem de ser true ou false.",
        )

    def test_response_does_not_echo_the_declaration(self):
        r = self.register(ano_nascimento=ANO_MENOR, autorizacao_encarregado=True)
        self.assertNotIn("autorizacao_encarregado", r.data)


class MeAutorizacaoTests(RegistoBase):
    def me(self, user):
        self.client.force_authenticate(user)
        r = self.client.get(reverse("me"))
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        return r.data

    def test_me_shows_declared_state_and_date(self):
        user = self.created(
            self.register(ano_nascimento=ANO_MENOR, autorizacao_encarregado=True)
        )
        data = self.me(user)
        self.assertEqual(data["consentimento_encarregado"], DECLARADO)
        self.assertIsNotNone(data["autorizacao_encarregado_em"])

    def test_me_shows_null_date_for_adults(self):
        data = self.me(self.created(self.register()))
        self.assertEqual(data["consentimento_encarregado"], NAO_NECESSARIO)
        self.assertIsNone(data["autorizacao_encarregado_em"])

    def test_date_is_read_only(self):
        user = self.created(self.register())
        self.client.force_authenticate(user)
        self.client.patch(
            reverse("me"),
            {
                "autorizacao_encarregado_em": "2020-01-01T00:00:00Z",
                "consentimento_encarregado": DECLARADO,
            },
            format="json",
        )
        user.refresh_from_db()
        self.assertIsNone(user.autorizacao_encarregado_em)
        self.assertEqual(user.consentimento_encarregado, NAO_NECESSARIO)

    def test_old_pending_accounts_are_untouched(self):
        antigo = CustomUser.objects.create_user(
            username="antigo@example.com",
            email="antigo@example.com",
            password=PASSWORD,
            user_type="learner",
            ano_nascimento=ANO_MENOR,
            consentimento_encarregado=PENDENTE,
        )
        data = self.me(antigo)
        self.assertEqual(data["consentimento_encarregado"], PENDENTE)
        self.assertIsNone(data["autorizacao_encarregado_em"])
        r = self.client.post(
            reverse("auth_login"),
            {"email": "antigo@example.com", "password": PASSWORD},
            format="json",
        )
        self.assertEqual(r.status_code, status.HTTP_200_OK)
