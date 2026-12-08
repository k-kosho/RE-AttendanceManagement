"""Data-preserving primary-key conversion for standalone tables."""

import copy
import uuid

from django.db import models


def _replace_primary_key(apps, schema_editor, app_label, model_name, use_uuid, original_pk_name="id"):
    alias = schema_editor.connection.alias
    old_model = apps.get_model(app_label, model_name)
    old_options = old_model._meta
    original_table = old_options.db_table
    temporary_table = f"{original_table}_pk_swap"

    if use_uuid:
        primary_key = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    elif original_pk_name != "id":
        primary_key = old_options.get_field(original_pk_name).clone()
        primary_key.primary_key = True
        primary_key.unique = False
    else:
        primary_key = models.BigAutoField(
            auto_created=True,
            primary_key=True,
            serialize=False,
            verbose_name="ID",
        )

    primary_key_name = "id" if use_uuid else original_pk_name
    attributes = {"__module__": __name__, primary_key_name: primary_key}
    for field in old_options.local_fields:
        if field.primary_key:
            if use_uuid and field.name != "id":
                cloned_field = field.clone()
                cloned_field.primary_key = False
                cloned_field.unique = True
                attributes[field.name] = cloned_field
            continue
        if not use_uuid and field.name == original_pk_name:
            continue
        cloned_field = field.clone()
        if isinstance(cloned_field, models.ForeignKey):
            cloned_field.remote_field.related_name = "+"
        if hasattr(cloned_field, "auto_now"):
            cloned_field.auto_now = False
            cloned_field.auto_now_add = False
        attributes[field.name] = cloned_field

    meta = type(
        "Meta",
        (),
        {
            "app_label": app_label,
            "db_table": temporary_table,
            "managed": True,
            # Create these after the old table has been dropped to avoid name collisions.
            "constraints": [],
            "indexes": [],
        },
    )
    attributes["Meta"] = meta
    temporary_model = type(f"{model_name}PKSwap{uuid.uuid4().hex}", (models.Model,), attributes)

    try:
        with schema_editor.connection.constraint_checks_disabled():
            schema_editor.create_model(temporary_model)

            pending = []
            batch_size = 500
            for row in old_model.objects.using(alias).iterator(chunk_size=batch_size):
                values = {
                    field.attname: getattr(row, field.attname)
                    for field in old_options.local_fields
                    if not field.primary_key and (use_uuid or field.name != original_pk_name)
                }
                if use_uuid and old_options.pk.name != "id":
                    values[old_options.pk.name] = getattr(row, old_options.pk.attname)
                elif not use_uuid and original_pk_name != "id":
                    values[original_pk_name] = getattr(row, original_pk_name)
                pending.append(temporary_model(**values))
                if len(pending) >= batch_size:
                    temporary_model.objects.using(alias).bulk_create(pending, batch_size=batch_size)
                    pending.clear()
            if pending:
                temporary_model.objects.using(alias).bulk_create(pending, batch_size=batch_size)

            schema_editor.delete_model(old_model)
            schema_editor.alter_db_table(temporary_model, temporary_table, original_table)
            temporary_model._meta.db_table = original_table

            for constraint in old_options.constraints:
                schema_editor.add_constraint(temporary_model, copy.deepcopy(constraint))
            for index in old_options.indexes:
                schema_editor.add_index(temporary_model, copy.deepcopy(index))
    finally:
        # Dynamic migration models are registered globally by Django's model
        # metaclass. Remove them after the table swap so test and command
        # processes don't see duplicate models for the original table.
        registry = temporary_model._meta.apps
        registry.all_models[app_label].pop(temporary_model._meta.model_name, None)
        registry.clear_cache()


def accounts_adminallowlist_to_uuid(apps, schema_editor):
    _replace_primary_key(apps, schema_editor, "accounts", "AdminAllowlist", True)


def accounts_adminallowlist_to_bigint(apps, schema_editor):
    _replace_primary_key(apps, schema_editor, "accounts", "AdminAllowlist", False)


def projects_projectassignment_to_uuid(apps, schema_editor):
    _replace_primary_key(apps, schema_editor, "projects", "ProjectAssignment", True)


def projects_projectassignment_to_bigint(apps, schema_editor):
    _replace_primary_key(apps, schema_editor, "projects", "ProjectAssignment", False)


def attendance_attendancedraft_to_uuid(apps, schema_editor):
    _replace_primary_key(apps, schema_editor, "attendance", "AttendanceDraft", True)


def attendance_attendancedraft_to_bigint(apps, schema_editor):
    _replace_primary_key(apps, schema_editor, "attendance", "AttendanceDraft", False)


def billing_userbillingprofile_to_uuid(apps, schema_editor):
    _replace_primary_key(apps, schema_editor, "billing", "UserBillingProfile", True)


def billing_userbillingprofile_to_bigint(apps, schema_editor):
    _replace_primary_key(apps, schema_editor, "billing", "UserBillingProfile", False)


def accounts_loginthrottle_to_uuid(apps, schema_editor):
    _replace_primary_key(apps, schema_editor, "accounts", "LoginThrottle", True, "email_digest")


def accounts_loginthrottle_to_email_digest(apps, schema_editor):
    _replace_primary_key(apps, schema_editor, "accounts", "LoginThrottle", False, "email_digest")


def billing_billnotice_to_uuid(apps, schema_editor):
    _replace_primary_key(apps, schema_editor, "billing", "BillNotice", True)


def billing_billnotice_to_bigint(apps, schema_editor):
    _replace_primary_key(apps, schema_editor, "billing", "BillNotice", False)


def operations_adminbatchlock_to_uuid(apps, schema_editor):
    _replace_primary_key(apps, schema_editor, "operations", "AdminBatchLock", True, "name")


def operations_adminbatchlock_to_name(apps, schema_editor):
    _replace_primary_key(apps, schema_editor, "operations", "AdminBatchLock", False, "name")
