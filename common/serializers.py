from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ObjectDoesNotExist
from rest_framework import serializers

User = get_user_model()


def build_model_serializer(model_obj, serializer, field_names, *args, **kwargs):
    """
    Based on https://stackoverflow.com/questions/297383
    Create a serializer on the fly where the Meta class's model
    and fields are set dynamically
    """

    class DynamicModelSerializer(serializer):
        representation = serializers.SerializerMethodField()

        class Meta:
            model = model_obj
            fields = field_names + ["representation"]

        def __init__(self, *args_init, **kwargs_init):
            kwargs_copy = kwargs_init.copy()
            # if "model" in kwargs_copy:
            #     del kwargs_copy["model"]
            super().__init__(*args_init, **kwargs_copy)

        def get_representation(self, obj):
            return str(obj)

    return DynamicModelSerializer


class UserSerializer(serializers.HyperlinkedModelSerializer):
    representation = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "is_active",
            "is_superuser",
            "representation",
        )
        read_only_fields = (
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "is_active",
        )

    def get_representation(self, obj):
        return str(obj)


class UserLoggedSerializer(UserSerializer):
    class Meta:
        model = User
        fields = (
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "is_active",
            "is_superuser",
            "representation",
            "theme",
            "primary_colour",
            "surface_colour",
        )
        # Make username and email not required otherwise updating
        # the theme via the dedicated endpoint will fail as these
        # fields are required by default in the UserSerializer
        extra_kwargs = {
            "username": {"required": False, "allow_null": False},
            "email": {"required": False, "allow_null": False},
        }


class LogEntrySerializer(serializers.ModelSerializer):
    representation = serializers.SerializerMethodField()
    id = serializers.SerializerMethodField()
    user_id = serializers.IntegerField(read_only=True)
    content_type_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = LogEntry
        fields = [
            "id",
            "representation",
            "action_flag",
            "user",
            "user_id",
            "content_type",
            "content_type_id",
            "action_time",
        ]

    def get_representation(self, obj):
        try:
            edited_object = obj.get_edited_object()
            return str(edited_object)
        except (AttributeError, ObjectDoesNotExist, TypeError, ValueError):
            return obj.object_repr

    def get_id(self, obj):
        return obj.object_id


class NavigationSerializer(serializers.ModelSerializer):
    app_verbose_name = serializers.SerializerMethodField()
    model_class_name = serializers.SerializerMethodField()
    model_verbose_name = serializers.SerializerMethodField()
    model_verbose_plural = serializers.SerializerMethodField()
    permissions = serializers.SerializerMethodField()

    class Meta:
        model = ContentType
        fields = [
            "id",
            "app_label",
            "model",
            "app_verbose_name",
            "model_class_name",
            "model_verbose_name",
            "model_verbose_plural",
            "permissions",
        ]

    def get_app_verbose_name(self, obj):
        return obj.app_verbose_name

    def get_model_class_name(self, obj):
        return obj.model_name

    def get_model_verbose_name(self, obj):
        return obj.model_verbose_name

    def get_model_verbose_plural(self, obj):
        return obj.model_verbose_plural

    def get_permissions(self, obj):
        return obj.permissions


class ListSerializer(serializers.ModelSerializer):
    def to_representation(self, instance):
        representation = super().to_representation(instance)
        if "approval" in representation:
            representation["approval"] = instance.approval_formatted()
        return representation


class ItemSerializer(serializers.ModelSerializer):
    pass
