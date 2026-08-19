        #!/bin/bash
        set -euo pipefail

        cat > /tmp/solution_patch.diff << '__SOLUTION__'
        diff --git a/.github/workflows/tests.yml b/.github/workflows/tests.yml
index 17a1fb3..f50d586 100644
--- a/.github/workflows/tests.yml
+++ b/.github/workflows/tests.yml
@@ -43,9 +43,6 @@ jobs:
       fail-fast: false
       matrix:
         django-version:
-          - 3.2.*
-          - 4.0.*
-          - 4.1.*
           - 4.2.*
           - 5.0.*
         python-version:
diff --git a/pyproject.toml b/pyproject.toml
index a0e6fe2..8eca31e 100644
--- a/pyproject.toml
+++ b/pyproject.toml
@@ -26,9 +26,6 @@ classifiers = [
   "Programming Language :: Python :: 3.11",
   "Programming Language :: Python :: 3.12",
   "Framework :: Django",
-  "Framework :: Django :: 3.2",
-  "Framework :: Django :: 4.0",
-  "Framework :: Django :: 4.1",
   "Framework :: Django :: 4.2",
   "Framework :: Django :: 5.0",
 ]
diff --git a/strawberry_django/fields/field.py b/strawberry_django/fields/field.py
index c5640f0..ad0eea2 100644
--- a/strawberry_django/fields/field.py
+++ b/strawberry_django/fields/field.py
@@ -36,7 +36,7 @@ from strawberry_django.arguments import argument
 from strawberry_django.descriptors import ModelProperty
 from strawberry_django.fields.base import StrawberryDjangoFieldBase
 from strawberry_django.filters import FILTERS_ARG, StrawberryDjangoFieldFilters
-from strawberry_django.optimizer import OptimizerStore
+from strawberry_django.optimizer import OptimizerStore, is_optimized_by_prefetching
 from strawberry_django.ordering import ORDER_ARG, StrawberryDjangoFieldOrdering
 from strawberry_django.pagination import StrawberryDjangoPagination
 from strawberry_django.permissions import filter_with_perms
@@ -46,6 +46,7 @@ from strawberry_django.resolvers import (
     default_qs_hook,
     django_getattr,
     django_resolver,
+    resolve_base_manager,
 )

 if TYPE_CHECKING:
@@ -222,7 +223,7 @@ class StrawberryDjangoField(
                 resolved = await result  # type: ignore

                 if isinstance(resolved, BaseManager):
-                    resolved = resolved.all()
+                    resolved = resolve_base_manager(resolved)

                 if isinstance(resolved, models.QuerySet):
                     if "info" not in kwargs:
@@ -237,7 +238,7 @@ class StrawberryDjangoField(
             return async_resolver()

         if isinstance(result, BaseManager):
-            result = result.all()
+            result = resolve_base_manager(result)

         if isinstance(result, models.QuerySet):
             if "info" not in kwargs:
@@ -279,6 +280,11 @@ class StrawberryDjangoField(
         return qs_hook

     def get_queryset(self, queryset, info, **kwargs):
+        # If the queryset been optimized at prefetch phase, this function has already been
+        # called by the optimizer extension, meaning we don't want to call it again
+        if is_optimized_by_prefetching(queryset):
+            return queryset
+
         queryset = run_type_get_queryset(queryset, self.django_type, info)
         queryset = super().get_queryset(
             filter_with_perms(queryset, info), info, **kwargs
diff --git a/strawberry_django/fields/types.py b/strawberry_django/fields/types.py
index 8f0f2f0..fcf7afd 100644
--- a/strawberry_django/fields/types.py
+++ b/strawberry_django/fields/types.py
@@ -18,7 +18,6 @@ from typing import (
     Union,
 )

-import django
 import strawberry
 from django.core.exceptions import FieldDoesNotExist, ImproperlyConfigured
 from django.db.models import Field, Model, fields
@@ -239,6 +238,7 @@ field_type_map: Dict[
     fields.IntegerField: int,
     fields.PositiveIntegerField: int,
     fields.PositiveSmallIntegerField: int,
+    fields.PositiveBigIntegerField: int,
     fields.SlugField: str,
     fields.SmallAutoField: strawberry.ID,
     fields.SmallIntegerField: int,
@@ -246,6 +246,7 @@ field_type_map: Dict[
     fields.TimeField: datetime.time,
     fields.URLField: str,
     fields.UUIDField: uuid.UUID,
+    json.JSONField: JSON,
     files.FileField: DjangoFileType,
     files.ImageField: DjangoImageType,
     related.ForeignKey: DjangoModelType,
@@ -256,18 +257,6 @@ field_type_map: Dict[
     reverse_related.OneToOneRel: DjangoModelType,
 }

-if hasattr(fields, "NullBooleanField"):
-    # NullBooleanField was deprecated and will soon be removed
-    field_type_map[fields.NullBooleanField] = Optional[bool]  # type: ignore
-
-if django.VERSION >= (3, 1):
-    field_type_map.update(
-        {
-            json.JSONField: JSON,
-            fields.PositiveBigIntegerField: int,
-        },
-    )
-
 try:
     from django.contrib.gis import geos
     from django.contrib.gis.db import models as geos_fields
diff --git a/strawberry_django/optimizer.py b/strawberry_django/optimizer.py
index a9c26f9..1463cc8 100644
--- a/strawberry_django/optimizer.py
+++ b/strawberry_django/optimizer.py
@@ -28,7 +28,13 @@ from django.db.models.fields.reverse_related import (
 )
 from django.db.models.manager import BaseManager
 from django.db.models.query import QuerySet
-from graphql import FieldNode, GraphQLObjectType, GraphQLOutputType, GraphQLWrappingType
+from graphql import (
+    FieldNode,
+    GraphQLObjectType,
+    GraphQLOutputType,
+    GraphQLWrappingType,
+    get_argument_values,
+)
 from graphql.execution.collect_fields import collect_sub_fields
 from graphql.language.ast import OperationType
 from graphql.type.definition import GraphQLResolveInfo, get_named_type
@@ -36,14 +42,18 @@ from strawberry import relay
 from strawberry.extensions import SchemaExtension
 from strawberry.lazy_type import LazyType
 from strawberry.object_type import StrawberryObjectDefinition
+from strawberry.relay.utils import SliceMetadata
 from strawberry.schema.schema import Schema
+from strawberry.schema.schema_converter import get_arguments
 from strawberry.type import get_object_definition
 from strawberry.types.info import Info
 from strawberry.utils.typing import eval_type
 from typing_extensions import assert_never, assert_type, get_args

 from strawberry_django.fields.types import resolve_model_field_name
+from strawberry_django.pagination import apply_window_pagination
 from strawberry_django.queryset import get_queryset_config, run_type_get_queryset
+from strawberry_django.relay import ListConnectionWithTotalCount
 from strawberry_django.resolvers import django_fetch

 from .descriptors import ModelProperty
@@ -63,6 +73,7 @@ from .utils.typing import (
 )

 if TYPE_CHECKING:
+    from strawberry.field import StrawberryField
     from strawberry.types.execution import ExecutionContext
     from strawberry.utils.await_maybe import AwaitableOrValue

@@ -75,6 +86,7 @@ __all__ = [
     "optimize",
 ]

+NESTED_PREFETCH_MARK = "_strawberry_nested_prefetch_optimized"
 _M = TypeVar("_M", bound=models.Model)

 _sentinel = object()
@@ -101,6 +113,8 @@ class OptimizerConfig:
             Enable `QuerySet.prefetch_related` optimizations
         enable_annotate:
             Enable `QuerySet.annotate` optimizations
+        enable_nested_relations_prefetch:
+            Enable prefetch of nested relations optimizations.
         prefetch_custom_queryset:
             Use custom instead of _base_manager for prefetch querysets

@@ -110,6 +124,7 @@ class OptimizerConfig:
     enable_select_related: bool = dataclasses.field(default=True)
     enable_prefetch_related: bool = dataclasses.field(default=True)
     enable_annotate: bool = dataclasses.field(default=True)
+    enable_nested_relations_prefetch: bool = dataclasses.field(default=True)
     prefetch_custom_queryset: bool = dataclasses.field(default=False)


@@ -299,7 +314,8 @@ class OptimizerStore:
                 if nested:  # If there are nested relations, dive deeper
                     fields.extend(
                         get_related_fields_with_prefix(
-                            nested, prefix=current_path + "__"
+                            nested,
+                            prefix=f"{current_path}{LOOKUP_SEP}",
                         )
                     )
             return fields
@@ -336,32 +352,149 @@ class OptimizerStore:

 def _get_prefetch_queryset(
     remote_model: type[models.Model],
-    field,
+    schema: Schema,
+    field: StrawberryField,
+    parent_type: GraphQLObjectType,
+    field_node: FieldNode,
+    *,
     config: OptimizerConfig | None,
     info: GraphQLResolveInfo,
+    related_field_id: str | None = None,
 ) -> QuerySet:
     qs = remote_model._base_manager.all()  # type: ignore
-    if not config or not config.prefetch_custom_queryset:
-        return qs

-    remote_type_defs = get_args(field.type_annotation.annotation)
-    if len(remote_type_defs) != 1:
-        raise TypeError(f"Expected exactly one remote type: {remote_type_defs}")
-    if type(remote_type_defs[0]) is ForwardRef:
-        remote_type = eval_type(
-            remote_type_defs[0],
-            field.type_annotation.namespace,
-            None,
+    if config and config.prefetch_custom_queryset and field.type_annotation is not None:
+        remote_type_defs = get_args(field.type_annotation.annotation)
+        if len(remote_type_defs) != 1:
+            raise TypeError(f"Expected exactly one remote type: {remote_type_defs}")
+
+        if type(remote_type_defs[0]) is ForwardRef:
+            remote_type = eval_type(
+                remote_type_defs[0],
+                field.type_annotation.namespace,
+                None,
+            )
+        else:
+            remote_type = remote_type_defs[0]
+
+        qs = run_type_get_queryset(
+            qs,
+            remote_type,
+            info=Info(
+                _raw_info=info,
+                _field=field,
+            ),
         )
-    else:
-        remote_type = remote_type_defs[0]

-    return run_type_get_queryset(
+    return _optimize_prefetch_queryset(
         qs,
-        remote_type,
-        # FIXME: Find out if the fact that info can be a GraphQLResolveInfo is a problem
-        info=info,  # type: ignore
+        schema,
+        field,
+        parent_type,
+        field_node,
+        config=config,
+        info=info,
+        related_field_id=related_field_id,
+    )
+
+
+def _optimize_prefetch_queryset(
+    qs: QuerySet[_M],
+    schema: Schema,
+    field: StrawberryField,
+    parent_type: GraphQLObjectType,
+    field_node: FieldNode,
+    *,
+    config: OptimizerConfig | None,
+    info: GraphQLResolveInfo,
+    related_field_id: str | None = None,
+) -> QuerySet[_M]:
+    from strawberry_django.fields.field import (
+        StrawberryDjangoConnectionExtension,
+        StrawberryDjangoField,
+    )
+
+    if (
+        not config
+        or not config.enable_nested_relations_prefetch
+        or related_field_id is None
+        or not isinstance(field, StrawberryDjangoField)
+        or is_optimized_by_prefetching(qs)
+    ):
+        return qs
+
+    mark_optimized = True
+
+    strawberry_schema = cast(Schema, info.schema._strawberry_schema)  # type: ignore
+    field_name = strawberry_schema.config.name_converter.from_field(field)
+    field_info = Info(
+        _raw_info=info,
+        _field=field,
     )
+    _field_args, field_kwargs = get_arguments(
+        field=field,
+        source=None,
+        info=field_info,
+        kwargs=get_argument_values(
+            parent_type.fields[field_name],
+            field_node,
+            info.variable_values,
+        ),
+        config=strawberry_schema.config,
+        scalar_registry=strawberry_schema.schema_converter.scalar_registry,
+    )
+    field_kwargs.pop("info", None)
+
+    # Disable the optimizer to avoid doint double optimization while running get_queryset
+    with DjangoOptimizerExtension.disabled():
+        qs = field.get_queryset(
+            qs,
+            field_info,
+            _strawberry_related_field_id=related_field_id,
+            **field_kwargs,
+        )
+
+        connection_extension = next(
+            (
+                e
+                for e in field.extensions
+                if isinstance(e, StrawberryDjangoConnectionExtension)
+            ),
+            None,
+        )
+        if connection_extension is not None:
+            connection_type_def = get_object_definition(
+                connection_extension.connection_type,
+                strict=True,
+            )
+            connection_type = (
+                connection_type_def.concrete_of
+                and connection_type_def.concrete_of.origin
+            )
+            if (
+                connection_type is relay.ListConnection
+                or connection_type is ListConnectionWithTotalCount
+            ):
+                slice_metadata = SliceMetadata.from_arguments(
+                    Info(_raw_info=info, _field=field),
+                    first=field_kwargs.get("first"),
+                    last=field_kwargs.get("last"),
+                    before=field_kwargs.get("before"),
+                    after=field_kwargs.get("after"),
+                )
+                qs = apply_window_pagination(
+                    qs,
+                    related_field_id=related_field_id,
+                    offset=slice_metadata.start,
+                    limit=slice_metadata.end - slice_metadata.start,
+                )
+            else:
+                mark_optimized = False
+
+    if mark_optimized:
+        qs = mark_optimized_by_prefetching(qs)
+
+    return qs


 def _get_selections(
@@ -583,6 +716,7 @@ def _get_model_hints(
                     )

                     if f_store is not None:
+                        related_field_id = None
                         if (
                             (config is None or config.enable_only)
                             and f_store.only
@@ -598,9 +732,10 @@ def _get_model_hints(
                                 f_store.only.append(model_field.object_id_field_name)
                                 f_store.only.append(model_field.content_type_field_name)
                             else:
-                                f_store.only.append(
-                                    remote_field.attname or remote_field.name,
+                                related_field_id = (
+                                    remote_field.attname or remote_field.name
                                 )
+                                f_store.only.append(related_field_id)

                         path_lookup = f"{path}{LOOKUP_SEP}"
                         if store.only and f_store.only:
@@ -627,15 +762,15 @@ def _get_model_hints(

                         cache.setdefault(remote_model, []).append((level, f_store))

-                        # If prefetch_custom_queryset is false, use _base_manager here
-                        # instead of _default_manager because we are getting related
-                        # objects, and not querying it directly. Else use the type's
-                        # get_queryset and model's custom QuerySet.
                         base_qs = _get_prefetch_queryset(
                             remote_model,
+                            schema,
                             field,
-                            config,
-                            info,
+                            parent_type,
+                            f_selection,
+                            config=config,
+                            info=f_info,
+                            related_field_id=related_field_id,
                         )
                         f_qs = f_store.apply(base_qs, info=f_info, config=config)
                         f_prefetch = Prefetch(path, queryset=f_qs)
@@ -671,12 +806,6 @@ def _get_model_hints_from_connection(
     cache: dict[type[models.Model], list[tuple[int, OptimizerStore]]] | None = None,
     level: int = 0,
 ) -> OptimizerStore | None:
-    # TODO: Connections are mostly used for pagination so it doesn't make sense for
-    # us to optimize those, as our prefetch would be thrown away causing an extra
-    # useless query. Is there a way for us to properly optimize this in the future?
-    if level > 0:
-        return None
-
     store = None

     n_type = object_definition.type_var_map.get("NodeType")
@@ -785,7 +914,7 @@ def optimize(

     # Avoid optimizing twice and also modify an already resolved queryset
     if (
-        get_queryset_config(qs).optimized or qs._result_cache is not None  # type: ignore
+        is_optimized(qs) or qs._result_cache is not None  # type: ignore
     ):
         return qs

@@ -843,6 +972,23 @@ def optimize(
     return qs


+def is_optimized(qs: QuerySet) -> bool:
+    return get_queryset_config(qs).optimized or is_optimized_by_prefetching(qs)
+
+
+def mark_optimized_by_prefetching(qs: QuerySet[_M]) -> QuerySet[_M]:
+    # This is a bit of a hack, but there is no easy way to mark a related manager
+    # as optimized at this phase, so we just add a mark to the queryset that
+    # we can check leater on using is_optimized_by_prefetching
+    return qs.annotate(**{
+        NESTED_PREFETCH_MARK: models.Value(True),
+    })
+
+
+def is_optimized_by_prefetching(qs: QuerySet) -> bool:
+    return NESTED_PREFETCH_MARK in qs.query.annotations
+
+
 optimizer: contextvars.ContextVar[DjangoOptimizerExtension | None] = (
     contextvars.ContextVar(
         "optimizer_ctx",
@@ -862,6 +1008,12 @@ class DjangoOptimizerExtension(SchemaExtension):
             Enable `QuerySet.select_related` optimizations
         enable_prefetch_related_optimization:
             Enable `QuerySet.prefetch_related` optimizations
+        enable_nested_relations_prefetch:
+            Enable prefetch of nested relations. This will allow for nested
+            relations to be prefetched even when using filters/ordering/pagination.
+            Note however that for connections, it will only work when for the
+            `ListConnection` and `ListConnectionWithTotalCount` types, as this optimization
+            is not safe to be applied automatically for custom connections.
         enable_annotate_optimization:
             Enable `QuerySet.annotate` optimizations

@@ -893,6 +1045,7 @@ class DjangoOptimizerExtension(SchemaExtension):
         enable_select_related_optimization: bool = True,
         enable_prefetch_related_optimization: bool = True,
         enable_annotate_optimization: bool = True,
+        enable_nested_relations_prefetch: bool = True,
         execution_context: ExecutionContext | None = None,
         prefetch_custom_queryset: bool = False,
     ):
@@ -901,6 +1054,7 @@ class DjangoOptimizerExtension(SchemaExtension):
         self.enable_select_related = enable_select_related_optimization
         self.enable_prefetch_related = enable_prefetch_related_optimization
         self.enable_annotate_optimization = enable_annotate_optimization
+        self.enable_nested_relations_prefetch = enable_nested_relations_prefetch
         self.prefetch_custom_queryset = prefetch_custom_queryset

     def on_execute(self) -> Generator[None, None, None]:
@@ -934,6 +1088,7 @@ class DjangoOptimizerExtension(SchemaExtension):
                 enable_prefetch_related=self.enable_prefetch_related,
                 enable_annotate=self.enable_annotate_optimization,
                 prefetch_custom_queryset=self.prefetch_custom_queryset,
+                enable_nested_relations_prefetch=self.enable_nested_relations_prefetch,
             )
             ret = django_fetch(optimize(qs=ret, info=info, config=config))

diff --git a/strawberry_django/pagination.py b/strawberry_django/pagination.py
index cbd24de..424701b 100644
--- a/strawberry_django/pagination.py
+++ b/strawberry_django/pagination.py
@@ -1,6 +1,9 @@
 from typing import TYPE_CHECKING, List, Optional, TypeVar, Union

 import strawberry
+from django.db import DEFAULT_DB_ALIAS
+from django.db.models import Count, Window
+from django.db.models.functions import RowNumber
 from strawberry.arguments import StrawberryArgument
 from strawberry.types import Info
 from strawberry.unset import UNSET, UnsetType
@@ -22,17 +25,90 @@ class OffsetPaginationInput:
     limit: int = -1


-def apply(pagination: Optional[object], queryset: _QS) -> _QS:
+def apply(
+    pagination: Optional[object],
+    queryset: _QS,
+    *,
+    related_field_id: Optional[str] = None,
+) -> _QS:
+    """Apply pagination to a queryset.
+
+    Args:
+    ----
+        pagination: The pagination input.
+        queryset: The queryset to apply pagination to.
+        related_field_id: The related field id to apply pagination to.
+          When provided, the pagination will be applied using window functions
+          instead of slicing the queryset.
+          Useful for prefetches, as those cannot be sliced after being filtered
+
+    """
     if pagination in (None, strawberry.UNSET):  # noqa: PLR6201
         return queryset

     if not isinstance(pagination, OffsetPaginationInput):
         raise TypeError(f"Don't know how to resolve pagination {pagination!r}")

-    start = pagination.offset
-    stop = start + pagination.limit
-
-    return queryset[start:stop]
+    if related_field_id is not None:
+        queryset = apply_window_pagination(
+            queryset,
+            related_field_id=related_field_id,
+            offset=pagination.offset,
+            limit=pagination.limit,
+        )
+    else:
+        start = pagination.offset
+        stop = start + pagination.limit
+        queryset = queryset[start:stop]
+
+    return queryset
+
+
+def apply_window_pagination(
+    queryset: _QS,
+    *,
+    related_field_id: str,
+    offset: int = 0,
+    limit: int = -1,
+) -> _QS:
+    """Apply pagination using window functions.
+
+    Useful for prefetches, as those cannot be sliced after being filtered.
+
+    This is based on the same solution that Django uses, which was implemented
+    in https://github.com/django/django/pull/15957
+
+    Args:
+    ----
+        queryset: The queryset to apply pagination to.
+        related_field_id: The related field id to apply pagination to.
+        offset: The offset to start the pagination from.
+        limit: The limit of items to return.
+
+    """
+    order_by = [
+        expr
+        for expr, _ in queryset.query.get_compiler(
+            using=queryset._db or DEFAULT_DB_ALIAS  # type: ignore
+        ).get_order_by()
+    ]
+    queryset = queryset.annotate(
+        _strawberry_row_number=Window(
+            RowNumber(),
+            partition_by=related_field_id,
+            order_by=order_by,
+        ),
+        _strawberry_total_count=Window(
+            Count(1),
+            partition_by=related_field_id,
+        ),
+    )
+    if offset:
+        queryset = queryset.filter(_strawberry_row_number__gt=offset)
+    if limit >= 0:
+        queryset = queryset.filter(_strawberry_row_number__lte=offset + limit)
+
+    return queryset


 class StrawberryDjangoPagination(StrawberryDjangoFieldBase):
@@ -81,8 +157,10 @@ class StrawberryDjangoPagination(StrawberryDjangoFieldBase):
         self,
         queryset: _QS,
         pagination: Optional[object] = None,
+        *,
+        related_field_id: Optional[str] = None,
     ) -> _QS:
-        return apply(pagination, queryset)
+        return apply(pagination, queryset, related_field_id=related_field_id)

     def get_queryset(
         self,
@@ -90,7 +168,12 @@ class StrawberryDjangoPagination(StrawberryDjangoFieldBase):
         info: Info,
         *,
         pagination: Optional[object] = None,
+        _strawberry_related_field_id: Optional[str] = None,
         **kwargs,
     ) -> _QS:
         queryset = super().get_queryset(queryset, info, **kwargs)
-        return self.apply_pagination(queryset, pagination)
+        return self.apply_pagination(
+            queryset,
+            pagination,
+            related_field_id=_strawberry_related_field_id,
+        )
diff --git a/strawberry_django/queryset.py b/strawberry_django/queryset.py
index d2f5b6a..d2457d4 100644
--- a/strawberry_django/queryset.py
+++ b/strawberry_django/queryset.py
@@ -1,9 +1,13 @@
+from __future__ import annotations
+
 import dataclasses
-from typing import Any, Optional, TypeVar
+from typing import TYPE_CHECKING, Any, TypeVar

 from django.db.models import Model
 from django.db.models.query import QuerySet
-from strawberry import Info
+
+if TYPE_CHECKING:
+    from strawberry import Info

 _M = TypeVar("_M", bound=Model)

@@ -23,7 +27,7 @@ def get_queryset_config(queryset: QuerySet) -> StrawberryDjangoQuerySetConfig:
 def run_type_get_queryset(
     qs: QuerySet[_M],
     origin: Any,
-    info: Optional[Info] = None,
+    info: Info | None = None,
 ) -> QuerySet[_M]:
     config = get_queryset_config(qs)
     get_queryset = getattr(origin, "get_queryset", None)
diff --git a/strawberry_django/relay.py b/strawberry_django/relay.py
index c2260b1..d3101bf 100644
--- a/strawberry_django/relay.py
+++ b/strawberry_django/relay.py
@@ -1,4 +1,5 @@
 import inspect
+import warnings
 from typing import (
     Any,
     Iterable,
@@ -12,16 +13,15 @@ from typing import (
     overload,
 )

-import django
 import strawberry
 from asgiref.sync import sync_to_async
 from django.db import models
 from strawberry import relay
 from strawberry.relay.exceptions import NodeIDAnnotationError
 from strawberry.relay.types import NodeIterableType
+from strawberry.type import StrawberryContainer, get_object_definition
 from strawberry.types.info import Info
 from strawberry.utils.await_maybe import AwaitableOrValue
-from strawberry.utils.inspect import in_async_context
 from typing_extensions import Literal, Self

 from strawberry_django.queryset import run_type_get_queryset
@@ -50,7 +50,30 @@ class ListConnectionWithTotalCount(relay.ListConnection[relay.NodeType]):
     @strawberry.field(description="Total quantity of existing nodes.")
     @django_resolver
     def total_count(self) -> Optional[int]:
+        from .optimizer import is_optimized_by_prefetching
+
         assert self.nodes is not None
+
+        if isinstance(self.nodes, models.QuerySet) and is_optimized_by_prefetching(
+            self.nodes
+        ):
+            result = cast(List[relay.NodeType], self.nodes._result_cache)  # type: ignore
+            try:
+                return (
+                    result[0]._strawberry_total_count  # type: ignore
+                    if result
+                    else 0
+                )
+            except AttributeError:
+                warnings.warn(
+                    (
+                        "Pagination annotations not found, falling back to QuerySet resolution. "
+                        "This might cause n+1 issues..."
+                    ),
+                    RuntimeWarning,
+                    stacklevel=2,
+                )
+
         total_count = None
         try:
             total_count = cast(
@@ -75,18 +98,28 @@ class ListConnectionWithTotalCount(relay.ListConnection[relay.NodeType]):
         last: Optional[int] = None,
         **kwargs: Any,
     ) -> AwaitableOrValue[Self]:
-        # FIXME: Asynchronous queryset iteration is only available on Django 4.1+.
-        # Remove this when Django we can remove support for django 4.0 and older
-        if django.VERSION < (4, 1) and in_async_context():
-            return sync_to_async(cls.resolve_connection)(  # type: ignore
-                nodes,
-                info=info,
-                before=before,
-                after=after,
-                first=first,
-                last=last,
-                **kwargs,
-            )
+        from strawberry_django.optimizer import is_optimized_by_prefetching
+
+        if isinstance(nodes, models.QuerySet) and is_optimized_by_prefetching(nodes):
+            try:
+                return cls.resolve_connection_from_cache(
+                    nodes,
+                    info=info,
+                    before=before,
+                    after=after,
+                    first=first,
+                    last=last,
+                    **kwargs,
+                )
+            except AttributeError:
+                warnings.warn(
+                    (
+                        "Pagination annotations not found, falling back to QuerySet resolution. "
+                        "This might cause N+1 issues..."
+                    ),
+                    RuntimeWarning,
+                    stacklevel=2,
+                )

         conn = super().resolve_connection(
             nodes,
@@ -111,6 +144,61 @@ class ListConnectionWithTotalCount(relay.ListConnection[relay.NodeType]):
         conn.nodes = nodes
         return conn

+    @classmethod
+    def resolve_connection_from_cache(
+        cls,
+        nodes: NodeIterableType[relay.NodeType],
+        *,
+        info: Info,
+        before: Optional[str] = None,
+        after: Optional[str] = None,
+        first: Optional[int] = None,
+        last: Optional[int] = None,
+        **kwargs: Any,
+    ) -> AwaitableOrValue[Self]:
+        """Resolve the connection from the prefetched cache.
+
+        NOTE: This will try to access `node._strawberry_total_count` and
+        `node._strawberry_row_number` attributes from the nodes. If they
+        don't exist, `AttriuteError` will be raised, meaning that we should
+        fallback to the queryset resolution.
+        """
+        result = nodes._result_cache  # type: ignore
+
+        type_def = get_object_definition(cls, strict=True)
+        field_def = type_def.get_field("edges")
+        assert field_def
+
+        field = field_def.resolve_type(type_definition=type_def)
+        while isinstance(field, StrawberryContainer):
+            field = field.of_type
+
+        edge_class = cast(relay.Edge[relay.NodeType], field)
+
+        edges: List[relay.Edge] = [
+            edge_class.resolve_edge(
+                cls.resolve_node(node, info=info, **kwargs),
+                cursor=node._strawberry_row_number - 1,
+            )
+            for node in result
+        ]
+        has_previous_page = (
+            nodes[0]._strawberry_row_number > 1  # type: ignore
+            if result
+            else False
+        )
+        has_next_page = result._strawberry_row_number < result if result else False
+
+        return cls(
+            edges=edges,
+            page_info=relay.PageInfo(
+                start_cursor=edges[0].cursor if edges else None,
+                end_cursor=edges[-1].cursor if edges else None,
+                has_previous_page=has_previous_page,
+                has_next_page=has_next_page,
+            ),
+        )
+

 @overload
 def resolve_model_nodes(
diff --git a/strawberry_django/resolvers.py b/strawberry_django/resolvers.py
index 77d1c97..c4e186b 100644
--- a/strawberry_django/resolvers.py
+++ b/strawberry_django/resolvers.py
@@ -184,3 +184,27 @@ def _django_getattr(
     if empty_file_descriptor_as_null and isinstance(result, FileDescriptor):
         result = None
     return result
+
+
+def resolve_base_manager(manager: BaseManager) -> Any:
+    if (result_instance := getattr(manager, "instance", None)) is not None:
+        prefetched_cache = getattr(result_instance, "_prefetched_objects_cache", {})
+        # Both ManyRelatedManager and RelatedManager are defined inside functions, which
+        # prevents us from importing and checking isinstance on them directly.
+        try:
+            # ManyRelatedManager
+            return list(prefetched_cache[manager.prefetch_cache_name])  # type: ignore
+        except (AttributeError, KeyError):
+            try:
+                # RelatedManager
+                result_field = manager.field  # type: ignore
+                cache_name = (
+                    # 5.1+ uses "cache_name" instead of "get_cache_name()
+                    getattr(result_field.remote_field, "cache_name", None)
+                    or result_field.remote_field.get_cache_name()
+                )
+                return list(prefetched_cache[cache_name])
+            except (AttributeError, KeyError):
+                pass
+
+    return manager.all()
diff --git a/tests/fields/test_input.py b/tests/fields/test_input.py
index c04b1a2..ab7d846 100644
--- a/tests/fields/test_input.py
+++ b/tests/fields/test_input.py
@@ -11,12 +11,6 @@ class InputFieldsModel(models.Model):
     default = models.IntegerField(default=1)
     blank = models.IntegerField(blank=True)
     null = models.IntegerField(null=True)
-    # NullBoleanField is deprecated and will be removed in Django 5.0
-    null_boolean = (
-        models.NullBooleanField()  # type: ignore
-        if hasattr(models, "NullBooleanField")
-        else models.BooleanField(null=True)
-    )


 def test_input_type():
@@ -27,7 +21,6 @@ def test_input_type():
         default: auto
         blank: auto
         null: auto
-        null_boolean: auto

     assert [
         (f.name, f.type) for f in get_object_definition(InputType, strict=True).fields
@@ -37,7 +30,6 @@ def test_input_type():
         ("default", StrawberryOptional(int)),
         ("blank", StrawberryOptional(int)),
         ("null", StrawberryOptional(int)),
-        ("null_boolean", StrawberryOptional(bool)),
     ]


@@ -49,7 +41,6 @@ def test_input_type_for_partial_update():
         default: auto
         blank: auto
         null: auto
-        null_boolean: auto

     assert [
         (f.name, f.type) for f in get_object_definition(InputType, strict=True).fields
@@ -59,7 +50,6 @@ def test_input_type_for_partial_update():
         ("default", StrawberryOptional(int)),
         ("blank", StrawberryOptional(int)),
         ("null", StrawberryOptional(int)),
-        ("null_boolean", StrawberryOptional(bool)),
     ]


diff --git a/tests/fields/test_types.py b/tests/fields/test_types.py
index e9f810e..1935c77 100644
--- a/tests/fields/test_types.py
+++ b/tests/fields/test_types.py
@@ -36,12 +36,6 @@ class FieldTypesModel(models.Model):
     generic_ip_address = models.GenericIPAddressField()
     integer = models.IntegerField()
     image = models.ImageField()
-    # NullBooleanField was deprecated and will soon be removed
-    null_boolean = (
-        models.NullBooleanField()  # type: ignore
-        if hasattr(models, "NullBooleanField")
-        else models.BooleanField(null=True)
-    )
     positive_big_integer = models.PositiveBigIntegerField()
     positive_integer = models.PositiveIntegerField()
     positive_small_integer = models.PositiveSmallIntegerField()
@@ -86,7 +80,6 @@ def test_field_types():
         generic_ip_address: auto
         integer: auto
         image: auto
-        null_boolean: auto
         positive_big_integer: auto
         positive_integer: auto
         positive_small_integer: auto
@@ -113,7 +106,6 @@ def test_field_types():
         ("generic_ip_address", str),
         ("integer", int),
         ("image", strawberry_django.DjangoImageType),
-        ("null_boolean", StrawberryOptional(bool)),
         ("positive_big_integer", int),
         ("positive_integer", int),
         ("positive_small_integer", int),
diff --git a/tests/filters/test_filters.py b/tests/filters/test_filters.py
index 406e4e9..111aa5b 100644
--- a/tests/filters/test_filters.py
+++ b/tests/filters/test_filters.py
@@ -2,7 +2,6 @@ import textwrap
 from enum import Enum
 from typing import Generic, List, Optional, TypeVar, cast

-import django
 import pytest
 import strawberry
 from django.test import override_settings
@@ -282,14 +281,6 @@ async def test_async_resolver_filter(fruits):
         async def fruits(self, filters: FruitFilter) -> List[Fruit]:
             queryset = models.Fruit.objects.all()
             queryset = strawberry_django.filters.apply(filters, queryset)
-            if django.VERSION < (4, 1):
-                from asgiref.sync import sync_to_async
-
-                @sync_to_async
-                def helper():
-                    return cast(List[Fruit], list(queryset))
-
-                return await helper()
             # cast fixes funny typing issue between list and List
             return cast(List[Fruit], [fruit async for fruit in queryset])

@@ -300,9 +291,8 @@ async def test_async_resolver_filter(fruits):
     assert isinstance(result, ExecutionResult)
     assert not result.errors
     assert result.data is not None
-    assert result.data["fruits"] == [
-        {"id": "1", "name": "strawberry"},
-    ]
+    assert len(result.data["fruits"]) == 1
+    assert result.data["fruits"][0]["name"] == "strawberry"


 def test_resolver_filter_with_inheritance(vegetables):
diff --git a/tests/filters/test_filters_v2.py b/tests/filters/test_filters_v2.py
index de170c9..3fff143 100644
--- a/tests/filters/test_filters_v2.py
+++ b/tests/filters/test_filters_v2.py
@@ -2,7 +2,6 @@
 from enum import Enum
 from typing import Any, List, Optional, cast

-import django
 import pytest
 import strawberry
 from django.db.models import Case, Count, Q, QuerySet, Value, When
@@ -448,14 +447,6 @@ async def test_async_resolver_filter(fruits):
             queryset = models.Fruit.objects.all()
             _info: Any = object()
             queryset = strawberry_django.filters.apply(filters, queryset, _info)
-            if django.VERSION < (4, 1):
-                from asgiref.sync import sync_to_async
-
-                @sync_to_async
-                def helper():
-                    return cast(List[Fruit], list(queryset))
-
-                return await helper()
             # cast fixes funny typing issue between list and List
             return cast(List[Fruit], [fruit async for fruit in queryset])

diff --git a/tests/projects/schema.py b/tests/projects/schema.py
index 2d082c1..d75dbbf 100644
--- a/tests/projects/schema.py
+++ b/tests/projects/schema.py
@@ -128,19 +128,30 @@ class MilestoneOrder:
     project: Optional[ProjectOrder]


-@strawberry_django.filter(Issue)
+@strawberry_django.filter(Issue, lookups=True)
 class IssueFilter:
+    name: strawberry.auto
+
     @strawberry_django.filter_field()
     def search(self, value: str, prefix: str) -> Q:
         return Q(name__contains=value)


+@strawberry_django.order(Issue)
+class IssueOrder:
+    name: strawberry.auto
+
+
 @strawberry_django.type(Milestone, filters=MilestoneFilter, order=MilestoneOrder)
 class MilestoneType(relay.Node):
     name: strawberry.auto
     due_date: strawberry.auto
     project: ProjectType
-    issues: List["IssueType"]
+    issues: List["IssueType"] = strawberry_django.field(
+        filters=IssueFilter,
+        order=IssueOrder,
+        pagination=True,
+    )

     @strawberry_django.field(
         prefetch_related=[
@@ -162,7 +173,9 @@ class MilestoneType(relay.Node):
         return self._my_issues  # type: ignore

     @strawberry_django.connection(
-        ListConnectionWithTotalCount["IssueType"], filters=IssueFilter
+        ListConnectionWithTotalCount["IssueType"],
+        field_name="issues",
+        filters=IssueFilter,
     )
     def issues_with_filters(self) -> List["IssueType"]:
         return self.issues.all()  # type: ignore
diff --git a/tests/projects/snapshots/schema.gql b/tests/projects/snapshots/schema.gql
index 57aa2e8..4aba3d1 100644
--- a/tests/projects/snapshots/schema.gql
+++ b/tests/projects/snapshots/schema.gql
@@ -241,6 +241,7 @@ input IssueAssigneeInputPartialListInput {
 }

 input IssueFilter {
+  name: StrFilterLookup
   AND: IssueFilter
   OR: IssueFilter
   NOT: IssueFilter
@@ -280,6 +281,10 @@ input IssueInputPartialWithoutId {
   issueAssignees: IssueAssigneeInputPartialListInput
 }

+input IssueOrder {
+  name: Ordering
+}
+
 type IssueType implements Node {
   """The Globally Unique ID of this object"""
   id: GlobalID!
@@ -366,7 +371,7 @@ type MilestoneType implements Node {
   name: String!
   dueDate: Date
   project: ProjectType!
-  issues: [IssueType!]!
+  issues(filters: IssueFilter, order: IssueOrder, pagination: OffsetPaginationInput): [IssueType!]!
   myIssues: [IssueType!]!
   issuesWithFilters(
     filters: IssueFilter
diff --git a/tests/projects/snapshots/schema_with_inheritance.gql b/tests/projects/snapshots/schema_with_inheritance.gql
index 5c45461..0e33523 100644
--- a/tests/projects/snapshots/schema_with_inheritance.gql
+++ b/tests/projects/snapshots/schema_with_inheritance.gql
@@ -64,6 +64,7 @@ The `ID` scalar type represents a unique identifier, often used to refetch an ob
 scalar GlobalID @specifiedBy(url: "https://relay.dev/graphql/objectidentification.htm")

 input IssueFilter {
+  name: StrFilterLookup
   AND: IssueFilter
   OR: IssueFilter
   NOT: IssueFilter
@@ -80,6 +81,10 @@ input IssueInputSubclass {
   extra: Int
 }

+input IssueOrder {
+  name: Ordering
+}
+
 type IssueType implements Node {
   """The Globally Unique ID of this object"""
   id: GlobalID!
@@ -156,7 +161,7 @@ type MilestoneType implements Node {
   name: String!
   dueDate: Date
   project: ProjectType!
-  issues: [IssueType!]!
+  issues(filters: IssueFilter, order: IssueOrder, pagination: OffsetPaginationInput): [IssueType!]!
   myIssues: [IssueType!]!
   issuesWithFilters(
     filters: IssueFilter
@@ -183,7 +188,7 @@ type MilestoneTypeSubclass implements Node {
   name: String!
   dueDate: Date
   project: ProjectType!
-  issues: [IssueType!]!
+  issues(filters: IssueFilter, order: IssueOrder, pagination: OffsetPaginationInput): [IssueType!]!
   myIssues: [IssueType!]!
   issuesWithFilters(
     filters: IssueFilter
@@ -219,6 +224,11 @@ input NodeInput {
   id: GlobalID!
 }

+input OffsetPaginationInput {
+  offset: Int! = 0
+  limit: Int! = -1
+}
+
 type OperationInfo {
   """List of messages returned by the operation."""
   messages: [OperationMessage!]!
diff --git a/tests/test_optimizer.py b/tests/test_optimizer.py
index 7dd7acf..7915e9e 100644
--- a/tests/test_optimizer.py
+++ b/tests/test_optimizer.py
@@ -619,7 +619,7 @@ def test_query_connection_nested(db, gql_client: GraphQLTestClient):
     for issue in t2_issues:
         t2.issues.add(issue)

-    with assert_num_queries(5):
+    with assert_num_queries(2 if DjangoOptimizerExtension.enabled.get() else 5):
         res = gql_client.query(query)

     assert res.data == {
@@ -1014,7 +1014,7 @@ def test_query_nested_connection_with_filter(db, gql_client: GraphQLTestClient):
     issue3 = IssueFactory.create(milestone=milestone, name="Bar Foo")
     IssueFactory.create(milestone=milestone, name="Bar Bin")

-    with assert_num_queries(5 if DjangoOptimizerExtension.enabled.get() else 2):
+    with assert_num_queries(2):
         res = gql_client.query(query, {"id": to_base64("MilestoneType", milestone.pk)})

     assert isinstance(res.data, dict)
@@ -1055,12 +1055,16 @@ def test_query_with_optimizer_paginated_prefetch():

     query1 = utils.generate_query(Query, enable_optimizer=False)
     query_str = """
+      fragment f on ProjectTypeWithPrefetch {
+         milestones (pagination: {limit: 1}) {
+           name
+         }
+      }
+
       query TestQuery {
         projects {
             name
-            milestones (pagination: {limit: 1}) {
-              name
-            }
+            ...f
         }
       }
     """
@@ -1104,3 +1108,158 @@ def test_query_with_optimizer_paginated_prefetch():
             },
         ],
     }
+
+
+@pytest.mark.django_db(transaction=True)
+def test_nested_prefetch_with_filter(db, gql_client: GraphQLTestClient):
+    query = """
+      query TestQuery ($id: GlobalID!) {
+        milestone(id: $id) {
+          id
+          name
+          issues (filters: {search: "Foo"}) {
+            id
+            name
+          }
+        }
+      }
+    """
+
+    milestone = MilestoneFactory.create()
+    issue1 = IssueFactory.create(milestone=milestone, name="Foo")
+    issue2 = IssueFactory.create(milestone=milestone, name="Foo Bar")
+    IssueFactory.create(milestone=milestone, name="Bar")
+    issue4 = IssueFactory.create(milestone=milestone, name="Bar Foo")
+    IssueFactory.create(milestone=milestone, name="Bar Bin")
+
+    with assert_num_queries(2):
+        res = gql_client.query(
+            query,
+            {"id": to_base64("MilestoneType", milestone.pk)},
+        )
+
+    assert isinstance(res.data, dict)
+    assert res.data == {
+        "milestone": {
+            "id": to_base64("MilestoneType", milestone.pk),
+            "name": milestone.name,
+            "issues": [
+                {
+                    "id": to_base64("IssueType", issue.pk),
+                    "name": issue.name,
+                }
+                for issue in [issue1, issue2, issue4]
+            ],
+        },
+    }
+
+
+@pytest.mark.django_db(transaction=True)
+def test_nested_prefetch_with_filter_and_pagination(db, gql_client: GraphQLTestClient):
+    query = """
+      query TestQuery ($id: GlobalID!) {
+        milestone(id: $id) {
+          id
+          name
+          issues (filters: {search: "Foo"}, pagination: {limit: 2}) {
+            id
+            name
+          }
+        }
+      }
+    """
+
+    milestone = MilestoneFactory.create()
+    issue1 = IssueFactory.create(milestone=milestone, name="Foo")
+    issue2 = IssueFactory.create(milestone=milestone, name="Foo Bar")
+    IssueFactory.create(milestone=milestone, name="Bar")
+    IssueFactory.create(milestone=milestone, name="Bar Foo")
+    IssueFactory.create(milestone=milestone, name="Bar Bin")
+
+    with assert_num_queries(2):
+        res = gql_client.query(
+            query,
+            {"id": to_base64("MilestoneType", milestone.pk)},
+        )
+
+    assert isinstance(res.data, dict)
+    assert res.data == {
+        "milestone": {
+            "id": to_base64("MilestoneType", milestone.pk),
+            "name": milestone.name,
+            "issues": [
+                {
+                    "id": to_base64("IssueType", issue.pk),
+                    "name": issue.name,
+                }
+                for issue in [issue1, issue2]
+            ],
+        },
+    }
+
+
+@pytest.mark.django_db(transaction=True)
+def test_nested_prefetch_with_multiple_levels(db, gql_client: GraphQLTestClient):
+    query = """
+      query TestQuery ($id: GlobalID!) {
+        milestone(id: $id) {
+          id
+          name
+          issues (order: { name: ASC }) {
+            id
+            name
+            tags {
+              id
+              name
+            }
+          }
+        }
+      }
+    """
+
+    milestone = MilestoneFactory.create()
+
+    issue1 = IssueFactory.create(milestone=milestone, name="2Foo")
+    issue2 = IssueFactory.create(milestone=milestone, name="1Foo")
+    issue3 = IssueFactory.create(milestone=milestone, name="4Foo")
+    issue4 = IssueFactory.create(milestone=milestone, name="3Foo")
+    issue5 = IssueFactory.create(milestone=milestone, name="5Foo")
+
+    tag1 = TagFactory.create()
+    issue1.tags.add(tag1)
+    issue2.tags.add(tag1)
+    tag2 = TagFactory.create()
+    issue2.tags.add(tag2)
+    issue3.tags.add(tag2)
+
+    with assert_num_queries(3 if DjangoOptimizerExtension.enabled.get() else 7):
+        res = gql_client.query(
+            query,
+            {"id": to_base64("MilestoneType", milestone.pk)},
+        )
+
+    expected_issues = [
+        {
+            "id": to_base64("IssueType", issue.pk),
+            "name": issue.name,
+            "tags": [
+                {"id": to_base64("TagType", tag.pk), "name": tag.name} for tag in tags
+            ],
+        }
+        for issue, tags in [
+            (issue2, [tag1, tag2]),
+            (issue1, [tag1]),
+            (issue4, []),
+            (issue3, [tag2]),
+            (issue5, []),
+        ]
+    ]
+
+    assert isinstance(res.data, dict)
+    assert res.data == {
+        "milestone": {
+            "id": to_base64("MilestoneType", milestone.pk),
+            "name": milestone.name,
+            "issues": expected_issues,
+        },
+    }

        __SOLUTION__

        cd /workspace/strawberry-django

        git apply --verbose /tmp/solution_patch.diff 2>&1 || \
        patch --fuzz=5 -p1 -i /tmp/solution_patch.diff 2>&1
