from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.tenancy.models import Membership

from .consentimento import (
    ANO_MINIMO_NASCIMENTO,
    TERMOS_VERSAO_ACTUAL,
    ano_actual,
    estado_consentimento,
    mensagem_autorizacao_em_falta,
    precisa_autorizacao,
)
from .institutional import is_reserved_email, is_technical_email
from .models import CustomUser


class UserRegistrationSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, validators=[validate_password])
    # Obsoleto (C-K5): o registo público cria sempre `learner`. O campo
    # continua aceite, para não partir o frontend em produção, mas é ignorado.
    # A promoção a criador faz-se só pelo admin.
    user_type = serializers.ChoiceField(
        choices=CustomUser.USER_TYPE_CHOICES,
        required=False,
        write_only=True,
        help_text=(
            "Obsoleto e ignorado: o registo público cria sempre uma conta "
            "`learner`. A promoção a criador é feita pelo admin."
        ),
    )
    email = serializers.EmailField(required=True)
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    # K3: idade e aceite dos termos são obrigatórios no registo.
    ano_nascimento = serializers.IntegerField(
        error_messages={
            "required": "Indica o ano de nascimento.",
            "null": "Indica o ano de nascimento.",
            "invalid": "Indica o ano de nascimento como um número (ex.: 2005).",
        }
    )
    aceita_termos = serializers.BooleanField(
        write_only=True,
        error_messages={
            "required": "Tens de aceitar os termos de utilização para criar conta.",
            "null": "Tens de aceitar os termos de utilização para criar conta.",
            "invalid": "Tens de aceitar os termos de utilização para criar conta.",
        },
    )
    marketing_opt_in = serializers.BooleanField(
        required=False,
        default=False,
        error_messages={"invalid": "`marketing_opt_in` tem de ser true ou false."},
    )
    # C-K6: obrigatório (true) só para quem está abaixo do limite de idade.
    autorizacao_encarregado = serializers.BooleanField(
        required=False,
        write_only=True,
        help_text=(
            "Declaração de que o encarregado de educação autoriza a conta. "
            "Obrigatória (true) abaixo dos 18 anos; ignorada a partir daí."
        ),
        error_messages={
            "invalid": "`autorizacao_encarregado` tem de ser true ou false.",
        },
    )

    class Meta:
        model = CustomUser
        fields = (
            "email",
            "password",
            "user_type",
            "first_name",
            "last_name",
            "ano_nascimento",
            "aceita_termos",
            "marketing_opt_in",
            "autorizacao_encarregado",
        )

    def validate_ano_nascimento(self, value):
        actual = ano_actual()
        if not ANO_MINIMO_NASCIMENTO <= value <= actual:
            raise serializers.ValidationError(
                f"O ano de nascimento tem de estar entre {ANO_MINIMO_NASCIMENTO} "
                f"e {actual}."
            )
        return value

    def validate(self, attrs):
        ano = attrs.get("ano_nascimento")
        if ano is not None and precisa_autorizacao(ano):
            if attrs.get("autorizacao_encarregado") is not True:
                raise serializers.ValidationError(
                    {"autorizacao_encarregado": mensagem_autorizacao_em_falta()}
                )
        return attrs

    def validate_aceita_termos(self, value):
        if value is not True:
            raise serializers.ValidationError(
                "Tens de aceitar os termos de utilização para criar conta."
            )
        return value

    def validate_email(self, value):
        # O domínio técnico é reservado às contas institucionais (D1/D12).
        if is_reserved_email(value):
            raise serializers.ValidationError("Enter a valid email address.")
        if CustomUser.objects.filter(email=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value

    def create(self, validated_data):
        user = CustomUser.objects.create_user(
            username=validated_data["email"],
            email=validated_data["email"],
            password=validated_data["password"],
            user_type="learner",
            first_name=validated_data.get("first_name", ""),
            last_name=validated_data.get("last_name", ""),
            ano_nascimento=validated_data["ano_nascimento"],
            termos_versao=TERMOS_VERSAO_ACTUAL,
            termos_aceites_em=timezone.now(),
            marketing_opt_in=validated_data.get("marketing_opt_in", False),
            consentimento_encarregado=estado_consentimento(
                validated_data["ano_nascimento"]
            ),
            autorizacao_encarregado_em=(
                timezone.now()
                if precisa_autorizacao(validated_data["ano_nascimento"])
                else None
            ),
        )
        return user


class MembershipSummarySerializer(serializers.Serializer):
    organizacao_id = serializers.UUIDField(source="organizacao.id")
    name = serializers.CharField(source="organizacao.name")
    code = serializers.CharField(
        source="organizacao.code",
        help_text="Código curto da escola (6 caracteres), usado no login institucional.",
    )
    role = serializers.ChoiceField(choices=Membership.ROLE_CHOICES)


class UserProfileSerializer(serializers.ModelSerializer):
    email = serializers.SerializerMethodField()
    first_name = serializers.SerializerMethodField()
    nome = serializers.SerializerMethodField()
    pontos = serializers.SerializerMethodField()
    nivel = serializers.SerializerMethodField()
    memberships = serializers.SerializerMethodField()

    class Meta:
        model = CustomUser
        fields = (
            "id",
            "email",
            "user_type",
            "first_name",
            "last_name",
            "nome",
            "pontos",
            "nivel",
            "must_change_password",
            "memberships",
        )
        read_only_fields = fields

    @staticmethod
    def _student_code(obj):
        membership = (
            obj.memberships.exclude(student_code__isnull=True)
            .order_by("joined_at")
            .first()
        )
        return membership.student_code if membership else None

    @extend_schema_field(serializers.EmailField(allow_null=True))
    def get_email(self, obj):
        # O email técnico das contas institucionais nunca sai da API (S10).
        return None if is_technical_email(obj.email) else obj.email

    @extend_schema_field(serializers.CharField())
    def get_first_name(self, obj):
        if obj.first_name or not is_technical_email(obj.email):
            return obj.first_name
        return self._student_code(obj) or ""

    @extend_schema_field(serializers.CharField())
    def get_nome(self, obj):
        nome = f"{self.get_first_name(obj)} {obj.last_name}".strip()
        return nome or self.get_email(obj) or f"Utilizador {obj.pk}"

    @extend_schema_field(serializers.IntegerField())
    def get_pontos(self, obj):
        # Carteira global: XP de todos os contextos (fonte: XPEvent).
        from apps.rankings.selectors import xp_total

        return xp_total(obj)

    @extend_schema_field(serializers.IntegerField())
    def get_nivel(self, obj):
        from apps.rankings.selectors import level_for

        return level_for(self.get_pontos(obj))

    @extend_schema_field(MembershipSummarySerializer(many=True))
    def get_memberships(self, obj):
        """Só as activas, em organizações activas (D13)."""
        memberships = (
            obj.memberships.filter(is_active=True, organizacao__is_active=True)
            .select_related("organizacao")
            .order_by("joined_at")
        )
        return MembershipSummarySerializer(memberships, many=True).data


class LoginResponseSerializer(serializers.Serializer):
    access_token = serializers.CharField()
    refresh_token = serializers.CharField()
    user = UserProfileSerializer()


class TokenPairResponseSerializer(serializers.Serializer):
    access_token = serializers.CharField()
    refresh_token = serializers.CharField()


class InstitutionalLoginSerializer(serializers.Serializer):
    school_code = serializers.CharField(
        max_length=20,
        help_text=(
            "Código curto da escola (`Organizacao.code`, 6 caracteres, ex.: "
            "K7M2QX). Não é o UUID da organização."
        ),
    )
    student_code = serializers.CharField(
        max_length=40, help_text="Número de aluno atribuído pela escola."
    )
    password = serializers.CharField(write_only=True, trim_whitespace=False)


class PasswordChangeSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_current_password(self, value):
        if not self.context["user"].check_password(value):
            raise serializers.ValidationError("A password actual está errada.")
        return value

    def validate(self, attrs):
        user = self.context["user"]
        if attrs["new_password"] == attrs["current_password"]:
            raise serializers.ValidationError(
                {"new_password": ["A nova password tem de ser diferente da actual."]}
            )
        try:
            validate_password(attrs["new_password"], user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"new_password": list(exc.messages)})
        return attrs
