        #!/bin/bash
        set -euo pipefail

        cat > /tmp/solution_patch.diff << '__SOLUTION__'
        diff --git a/README.md b/README.md
index aeba60cb..890d8de2 100644
--- a/README.md
+++ b/README.md
@@ -1,6 +1,6 @@
 # datamodel-code-generator

-This code generator creates [pydantic](https://docs.pydantic.dev/) model, [dataclasses.dataclass](https://docs.python.org/3/library/dataclasses.html) and [typing.TypedDict](https://docs.python.org/3/library/typing.html#typing.TypedDict) from an openapi file and others.
+This code generator creates [pydantic v1 and v2](https://docs.pydantic.dev/) model, [dataclasses.dataclass](https://docs.python.org/3/library/dataclasses.html) and [typing.TypedDict](https://docs.python.org/3/library/typing.html#typing.TypedDict) from an openapi file and others.

 [![Build Status](https://github.com/koxudaxi/datamodel-code-generator/workflows/Test/badge.svg)](https://github.com/koxudaxi/datamodel-code-generator/actions?query=workflow%3ATest)
 [![PyPI version](https://badge.fury.io/py/datamodel-code-generator.svg)](https://pypi.python.org/pypi/datamodel-code-generator)
@@ -258,7 +258,8 @@ These OSS projects use datamodel-code-generator to generate many models. See the
 -  Python dictionary (it will be converted to JSON Schema)

 ## Supported output types
-- [pydantic](https://docs.pydantic.dev/).BaseModel
+- [pydantic](https://docs.pydantic.dev/1.10/).BaseModel
+- [pydantic_v2](https://docs.pydantic.dev/2.0/).BaseModel
 - [dataclasses.dataclass](https://docs.python.org/3/library/dataclasses.html)
 - [typing.TypedDict](https://docs.python.org/3/library/typing.html#typing.TypedDict)

@@ -297,7 +298,7 @@ usage: datamodel-codegen [-h] [--input INPUT] [--url URL]
                          [--http-headers HTTP_HEADER [HTTP_HEADER ...]]
                          [--http-ignore-tls]
                          [--input-file-type {auto,openapi,jsonschema,json,yaml,dict,csv}]
-                         [--output-model-type {pydantic.BaseModel,dataclasses.dataclass,typing.TypedDict}]
+                         [--output-model-type {pydantic.BaseModel,pydantic_v2.BaseModel,dataclasses.dataclass,typing.TypedDict}]
                          [--openapi-scopes {schemas,paths,tags,parameters} [{schemas,paths,tags,parameters} ...]]
                          [--output OUTPUT] [--base-class BASE_CLASS]
                          [--field-constraints] [--use-annotated]
@@ -348,7 +349,7 @@ options:
                         certificate
   --input-file-type {auto,openapi,jsonschema,json,yaml,dict,csv}
                         Input file type (default: auto)
-  --output-model-type {pydantic.BaseModel,dataclasses.dataclass,typing.TypedDict}
+  --output-model-type {pydantic.BaseModel,pydantic_v2.BaseModel,dataclasses.dataclass,typing.TypedDict}
                         Output model type (default: pydantic.BaseModel)
   --openapi-scopes {schemas,paths,tags,parameters} [{schemas,paths,tags,parameters} ...]
                         Scopes of OpenAPI model generation (default: schemas)
diff --git a/datamodel_code_generator/__init__.py b/datamodel_code_generator/__init__.py
index 208f8738..675cd3c7 100644
--- a/datamodel_code_generator/__init__.py
+++ b/datamodel_code_generator/__init__.py
@@ -179,6 +179,7 @@ RAW_DATA_TYPES: List[InputFileType] = [

 class DataModelType(Enum):
     PydanticBaseModel = 'pydantic.BaseModel'
+    PydanticV2BaseModel = 'pydantic_v2.BaseModel'
     DataclassesDataclass = 'dataclasses.dataclass'
     TypingTypedDict = 'typing.TypedDict'

diff --git a/datamodel_code_generator/imports.py b/datamodel_code_generator/imports.py
index 9401b7b6..79b94ee8 100644
--- a/datamodel_code_generator/imports.py
+++ b/datamodel_code_generator/imports.py
@@ -64,13 +64,16 @@ IMPORT_ANNOTATED = Import.from_full_path('typing.Annotated')
 IMPORT_ANNOTATED_BACKPORT = Import.from_full_path('typing_extensions.Annotated')
 IMPORT_ANY = Import.from_full_path('typing.Any')
 IMPORT_LIST = Import.from_full_path('typing.List')
+IMPORT_SET = Import.from_full_path('typing.Set')
 IMPORT_UNION = Import.from_full_path('typing.Union')
 IMPORT_OPTIONAL = Import.from_full_path('typing.Optional')
 IMPORT_LITERAL = Import.from_full_path('typing.Literal')
 IMPORT_LITERAL_BACKPORT = Import.from_full_path('typing_extensions.Literal')
 IMPORT_SEQUENCE = Import.from_full_path('typing.Sequence')
+IMPORT_FROZEN_SET = Import.from_full_path('typing.FrozenSet')
 IMPORT_MAPPING = Import.from_full_path('typing.Mapping')
 IMPORT_ABC_SEQUENCE = Import.from_full_path('collections.abc.Sequence')
+IMPORT_ABC_SET = Import.from_full_path('collections.abc.Set')
 IMPORT_ABC_MAPPING = Import.from_full_path('collections.abc.Mapping')
 IMPORT_ENUM = Import.from_full_path('enum.Enum')
 IMPORT_ANNOTATIONS = Import.from_full_path('__future__.annotations')
diff --git a/datamodel_code_generator/model/__init__.py b/datamodel_code_generator/model/__init__.py
index 7916e541..c5e4a77b 100644
--- a/datamodel_code_generator/model/__init__.py
+++ b/datamodel_code_generator/model/__init__.py
@@ -21,7 +21,7 @@ def get_data_model_types(
     data_model_type: DataModelType, target_python_version: PythonVersion
 ) -> DataModelSet:
     from .. import DataModelType
-    from . import dataclass, pydantic, rootmodel, typed_dict
+    from . import dataclass, pydantic, pydantic_v2, rootmodel, typed_dict
     from .types import DataTypeManager

     if data_model_type == DataModelType.PydanticBaseModel:
@@ -32,6 +32,14 @@ def get_data_model_types(
             data_type_manager=pydantic.DataTypeManager,
             dump_resolve_reference_action=pydantic.dump_resolve_reference_action,
         )
+    elif data_model_type == DataModelType.PydanticV2BaseModel:
+        return DataModelSet(
+            data_model=pydantic_v2.BaseModel,
+            root_model=pydantic_v2.RootModel,
+            field_model=pydantic_v2.DataModelField,
+            data_type_manager=pydantic_v2.DataTypeManager,
+            dump_resolve_reference_action=pydantic.dump_resolve_reference_action,
+        )
     elif data_model_type == DataModelType.DataclassesDataclass:
         return DataModelSet(
             data_model=dataclass.DataClass,
diff --git a/datamodel_code_generator/model/pydantic/base_model.py b/datamodel_code_generator/model/pydantic/base_model.py
index 800a0e9e..7fd74737 100644
--- a/datamodel_code_generator/model/pydantic/base_model.py
+++ b/datamodel_code_generator/model/pydantic/base_model.py
@@ -1,5 +1,6 @@
 from __future__ import annotations

+from abc import ABC
 from pathlib import Path
 from typing import Any, ClassVar, DefaultDict, Dict, List, Optional, Set, Tuple

@@ -50,6 +51,7 @@ class DataModelField(DataModelFieldBase):
     }
     _COMPARE_EXPRESSIONS: ClassVar[Set[str]] = {'gt', 'ge', 'lt', 'le'}
     constraints: Optional[Constraints] = None
+    _PARSE_METHOD: ClassVar[str] = 'parse_obj'

     @property
     def method(self) -> Optional[str]:
@@ -111,13 +113,17 @@ class DataModelField(DataModelFieldBase):
                     and isinstance(data_type.reference.source, BaseModel)
                     and isinstance(self.default, list)
                 ):  # pragma: no cover
-                    return f'lambda :[{data_type.alias or data_type.reference.source.class_name}.parse_obj(v) for v in {repr(self.default)}]'
+                    return f'lambda :[{data_type.alias or data_type.reference.source.class_name}.{self._PARSE_METHOD}(v) for v in {repr(self.default)}]'
             elif data_type.reference and isinstance(
                 data_type.reference.source, BaseModel
             ):  # pragma: no cover
-                return f'lambda :{data_type.alias or data_type.reference.source.class_name}.parse_obj({repr(self.default)})'
+                return f'lambda :{data_type.alias or data_type.reference.source.class_name}.{self._PARSE_METHOD}({repr(self.default)})'
         return None

+    def _process_data_in_str(self, data: Dict[str, Any]) -> None:
+        if self.const:
+            data['const'] = True
+
     def __str__(self) -> str:
         data: Dict[str, Any] = {
             k: v for k, v in self.extras.items() if k not in self._EXCLUDE_FIELD_KEYS
@@ -140,8 +146,7 @@ class DataModelField(DataModelFieldBase):
         if self.use_field_description:
             data.pop('description', None)  # Description is part of field docstring

-        if self.const:
-            data['const'] = True
+        self._process_data_in_str(data)

         discriminator = data.pop('discriminator', None)
         if discriminator:
@@ -184,15 +189,12 @@ class DataModelField(DataModelFieldBase):
         return f'Annotated[{self.type_hint}, {str(self)}]'


-class BaseModel(DataModel):
-    TEMPLATE_FILE_PATH: ClassVar[str] = 'pydantic/BaseModel.jinja2'
-    BASE_CLASS: ClassVar[str] = 'pydantic.BaseModel'
-
+class BaseModelBase(DataModel, ABC):
     def __init__(
         self,
         *,
         reference: Reference,
-        fields: List[DataModelField],
+        fields: List[DataModelFieldBase],
         decorators: Optional[List[str]] = None,
         base_classes: Optional[List[Reference]] = None,
         custom_base_class: Optional[str] = None,
@@ -206,7 +208,7 @@ class BaseModel(DataModel):
         methods: List[str] = [field.method for field in fields if field.method]

         super().__init__(
-            fields=fields,  # type: ignore
+            fields=fields,
             reference=reference,
             decorators=decorators,
             base_classes=base_classes,
@@ -220,6 +222,58 @@ class BaseModel(DataModel):
             nullable=nullable,
         )

+    @property
+    def imports(self) -> Tuple[Import, ...]:
+        if any(f for f in self.fields if f.field):
+            return chain_as_tuple(super().imports, (IMPORT_FIELD,))
+        return super().imports
+
+    @cached_property
+    def template_file_path(self) -> Path:
+        # This property is for Backward compatibility
+        # Current version supports '{custom_template_dir}/BaseModel.jinja'
+        # But, Future version will support only '{custom_template_dir}/pydantic/BaseModel.jinja'
+        if self._custom_template_dir is not None:
+            custom_template_file_path = (
+                self._custom_template_dir / Path(self.TEMPLATE_FILE_PATH).name
+            )
+            if custom_template_file_path.exists():
+                return custom_template_file_path
+        return super().template_file_path
+
+
+class BaseModel(BaseModelBase):
+    TEMPLATE_FILE_PATH: ClassVar[str] = 'pydantic/BaseModel.jinja2'
+    BASE_CLASS: ClassVar[str] = 'pydantic.BaseModel'
+
+    def __init__(
+        self,
+        *,
+        reference: Reference,
+        fields: List[DataModelFieldBase],
+        decorators: Optional[List[str]] = None,
+        base_classes: Optional[List[Reference]] = None,
+        custom_base_class: Optional[str] = None,
+        custom_template_dir: Optional[Path] = None,
+        extra_template_data: Optional[DefaultDict[str, Any]] = None,
+        path: Optional[Path] = None,
+        description: Optional[str] = None,
+        default: Any = UNDEFINED,
+        nullable: bool = False,
+    ) -> None:
+        super().__init__(
+            reference=reference,
+            fields=fields,
+            decorators=decorators,
+            base_classes=base_classes,
+            custom_base_class=custom_base_class,
+            custom_template_dir=custom_template_dir,
+            extra_template_data=extra_template_data,
+            path=path,
+            description=description,
+            default=default,
+            nullable=nullable,
+        )
         config_parameters: Dict[str, Any] = {}

         additionalProperties = self.extra_template_data.get('additionalProperties')
@@ -250,22 +304,3 @@ class BaseModel(DataModel):
             from datamodel_code_generator.model.pydantic import Config

             self.extra_template_data['config'] = Config.parse_obj(config_parameters)
-
-    @property
-    def imports(self) -> Tuple[Import, ...]:
-        if any(f for f in self.fields if f.field):
-            return chain_as_tuple(super().imports, (IMPORT_FIELD,))
-        return super().imports
-
-    @cached_property
-    def template_file_path(self) -> Path:
-        # This property is for Backward compatibility
-        # Current version supports '{custom_template_dir}/BaseModel.jinja'
-        # But, Future version will support only '{custom_template_dir}/pydantic/BaseModel.jinja'
-        if self._custom_template_dir is not None:
-            custom_template_file_path = (
-                self._custom_template_dir / Path(self.TEMPLATE_FILE_PATH).name
-            )
-            if custom_template_file_path.exists():
-                return custom_template_file_path
-        return super().template_file_path
diff --git a/datamodel_code_generator/model/pydantic/types.py b/datamodel_code_generator/model/pydantic/types.py
index c609c0d9..a5f15535 100644
--- a/datamodel_code_generator/model/pydantic/types.py
+++ b/datamodel_code_generator/model/pydantic/types.py
@@ -1,7 +1,7 @@
 from __future__ import annotations

 from decimal import Decimal
-from typing import Any, Dict, Optional, Sequence, Set, Type
+from typing import Any, ClassVar, Dict, Optional, Sequence, Set, Type

 from datamodel_code_generator.format import PythonVersion
 from datamodel_code_generator.imports import (
@@ -51,6 +51,7 @@ from datamodel_code_generator.types import DataTypeManager as _DataTypeManager
 def type_map_factory(
     data_type: Type[DataType],
     strict_types: Sequence[StrictTypes],
+    pattern_key: str,
 ) -> Dict[Types, DataType]:
     data_type_int = data_type(type='int')
     data_type_float = data_type(type='float')
@@ -83,7 +84,7 @@ def type_map_factory(
             strict=StrictTypes.str in strict_types,
             # https://github.com/horejsek/python-fastjsonschema/blob/61c6997a8348b8df9b22e029ca2ba35ef441fbb8/fastjsonschema/draft04.py#L31
             kwargs={
-                'regex': r"r'^(([a-zA-Z0-9]|[a-zA-Z0-9][a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])\.)*([A-Za-z0-9]|[A-Za-z0-9][A-Za-z0-9\-]{0,61}[A-Za-z0-9])\Z'",
+                pattern_key: r"r'^(([a-zA-Z0-9]|[a-zA-Z0-9][a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])\.)*([A-Za-z0-9]|[A-Za-z0-9][A-Za-z0-9\-]{0,61}[A-Za-z0-9])\Z'",
                 **({'strict': True} if StrictTypes.str in strict_types else {}),
             },
         ),
@@ -109,19 +110,6 @@ def strict_type_map_factory(data_type: Type[DataType]) -> Dict[StrictTypes, Data
     }


-kwargs_schema_to_model: Dict[str, str] = {
-    'exclusiveMinimum': 'gt',
-    'minimum': 'ge',
-    'exclusiveMaximum': 'lt',
-    'maximum': 'le',
-    'multipleOf': 'multiple_of',
-    'minItems': 'min_items',
-    'maxItems': 'max_items',
-    'minLength': 'min_length',
-    'maxLength': 'max_length',
-    'pattern': 'regex',
-}
-
 number_kwargs: Set[str] = {
     'exclusiveMinimum',
     'minimum',
@@ -146,15 +134,9 @@ escape_characters = str.maketrans(
 )


-def transform_kwargs(kwargs: Dict[str, Any], filter_: Set[str]) -> Dict[str, str]:
-    return {
-        kwargs_schema_to_model.get(k, k): v
-        for (k, v) in kwargs.items()
-        if v is not None and k in filter_
-    }
-
-
 class DataTypeManager(_DataTypeManager):
+    PATTERN_KEY: ClassVar[str] = 'regex'
+
     def __init__(
         self,
         python_version: PythonVersion = PythonVersion.PY_37,
@@ -176,17 +158,40 @@ class DataTypeManager(_DataTypeManager):
         self.type_map: Dict[Types, DataType] = type_map_factory(
             self.data_type,
             strict_types=self.strict_types,
+            pattern_key=self.PATTERN_KEY,
         )
         self.strict_type_map: Dict[StrictTypes, DataType] = strict_type_map_factory(
             self.data_type,
         )

+        self.kwargs_schema_to_model: Dict[str, str] = {
+            'exclusiveMinimum': 'gt',
+            'minimum': 'ge',
+            'exclusiveMaximum': 'lt',
+            'maximum': 'le',
+            'multipleOf': 'multiple_of',
+            'minItems': 'min_items',
+            'maxItems': 'max_items',
+            'minLength': 'min_length',
+            'maxLength': 'max_length',
+            'pattern': self.PATTERN_KEY,
+        }
+
+    def transform_kwargs(
+        self, kwargs: Dict[str, Any], filter_: Set[str]
+    ) -> Dict[str, str]:
+        return {
+            self.kwargs_schema_to_model.get(k, k): v
+            for (k, v) in kwargs.items()
+            if v is not None and k in filter_
+        }
+
     def get_data_int_type(
         self,
         types: Types,
         **kwargs: Any,
     ) -> DataType:
-        data_type_kwargs: Dict[str, Any] = transform_kwargs(kwargs, number_kwargs)
+        data_type_kwargs: Dict[str, Any] = self.transform_kwargs(kwargs, number_kwargs)
         strict = StrictTypes.int in self.strict_types
         if data_type_kwargs:
             if not strict:
@@ -217,7 +222,7 @@ class DataTypeManager(_DataTypeManager):
         types: Types,
         **kwargs: Any,
     ) -> DataType:
-        data_type_kwargs = transform_kwargs(kwargs, number_kwargs)
+        data_type_kwargs = self.transform_kwargs(kwargs, number_kwargs)
         strict = StrictTypes.float in self.strict_types
         if data_type_kwargs:
             if not strict:
@@ -244,7 +249,7 @@ class DataTypeManager(_DataTypeManager):
         return self.type_map[types]

     def get_data_decimal_type(self, types: Types, **kwargs: Any) -> DataType:
-        data_type_kwargs = transform_kwargs(kwargs, number_kwargs)
+        data_type_kwargs = self.transform_kwargs(kwargs, number_kwargs)
         if data_type_kwargs:
             return self.data_type.from_import(
                 IMPORT_CONDECIMAL,
@@ -253,22 +258,24 @@ class DataTypeManager(_DataTypeManager):
         return self.type_map[types]

     def get_data_str_type(self, types: Types, **kwargs: Any) -> DataType:
-        data_type_kwargs: Dict[str, Any] = transform_kwargs(kwargs, string_kwargs)
+        data_type_kwargs: Dict[str, Any] = self.transform_kwargs(kwargs, string_kwargs)
         strict = StrictTypes.str in self.strict_types
         if data_type_kwargs:
             if strict:
                 data_type_kwargs['strict'] = True
-            if 'regex' in data_type_kwargs:
-                escaped_regex = data_type_kwargs['regex'].translate(escape_characters)
+            if self.PATTERN_KEY in data_type_kwargs:
+                escaped_regex = data_type_kwargs[self.PATTERN_KEY].translate(
+                    escape_characters
+                )
                 # TODO: remove unneeded escaped characters
-                data_type_kwargs['regex'] = f"r'{escaped_regex}'"
+                data_type_kwargs[self.PATTERN_KEY] = f"r'{escaped_regex}'"
             return self.data_type.from_import(IMPORT_CONSTR, kwargs=data_type_kwargs)
         if strict:
             return self.strict_type_map[StrictTypes.str]
         return self.type_map[types]

     def get_data_bytes_type(self, types: Types, **kwargs: Any) -> DataType:
-        data_type_kwargs: Dict[str, Any] = transform_kwargs(kwargs, byes_kwargs)
+        data_type_kwargs: Dict[str, Any] = self.transform_kwargs(kwargs, byes_kwargs)
         strict = StrictTypes.bytes in self.strict_types
         if data_type_kwargs:
             if not strict:
diff --git a/datamodel_code_generator/model/pydantic_v2/__init__.py b/datamodel_code_generator/model/pydantic_v2/__init__.py
new file mode 100644
index 00000000..680a4b69
--- /dev/null
+++ b/datamodel_code_generator/model/pydantic_v2/__init__.py
@@ -0,0 +1,21 @@
+from __future__ import annotations
+
+from typing import Optional
+
+from pydantic import BaseModel as _BaseModel
+
+from .base_model import BaseModel, DataModelField
+from .root_model import RootModel
+from .types import DataTypeManager
+
+
+class ConfigDict(_BaseModel):
+    extra: Optional[str] = None
+    title: Optional[str] = None
+    populate_by_name: Optional[bool] = None
+    allow_extra_fields: Optional[bool] = None
+    frozen: Optional[bool] = None
+    arbitrary_types_allowed: Optional[bool] = None
+
+
+__all__ = ['BaseModel', 'DataModelField', 'RootModel', 'DataTypeManager']
diff --git a/datamodel_code_generator/model/pydantic_v2/base_model.py b/datamodel_code_generator/model/pydantic_v2/base_model.py
new file mode 100644
index 00000000..bb32bc90
--- /dev/null
+++ b/datamodel_code_generator/model/pydantic_v2/base_model.py
@@ -0,0 +1,146 @@
+from __future__ import annotations
+
+from pathlib import Path
+from typing import (
+    Any,
+    ClassVar,
+    DefaultDict,
+    Dict,
+    List,
+    NamedTuple,
+    Optional,
+    Set,
+)
+
+from pydantic import Field
+
+from datamodel_code_generator.model.base import UNDEFINED, DataModelFieldBase
+from datamodel_code_generator.model.pydantic.base_model import (
+    BaseModelBase,
+)
+from datamodel_code_generator.model.pydantic.base_model import (
+    Constraints as _Constraints,
+)
+from datamodel_code_generator.model.pydantic.base_model import (
+    DataModelField as DataModelFieldV1,
+)
+from datamodel_code_generator.model.pydantic_v2.imports import IMPORT_CONFIG_DICT
+from datamodel_code_generator.reference import Reference
+from datamodel_code_generator.util import model_validator
+
+
+class Constraints(_Constraints):
+    # To override existing pattern alias
+    regex: Optional[str] = Field(None, alias='regex')
+    pattern: Optional[str] = Field(None, alias='pattern')
+
+    @model_validator(mode='before')
+    def validate_min_max_items(cls, values: Dict[str, Any]) -> Dict[str, Any]:
+        min_items = values.pop('minItems', None)
+        if min_items is not None:
+            values['minLength'] = min_items
+        max_items = values.pop('maxItems', None)
+        if max_items is not None:
+            values['maxLength'] = max_items
+        return values
+
+
+class DataModelField(DataModelFieldV1):
+    _EXCLUDE_FIELD_KEYS: ClassVar[Set[str]] = {
+        'alias',
+        'default',
+        'gt',
+        'ge',
+        'lt',
+        'le',
+        'multiple_of',
+        'min_length',
+        'max_length',
+        'pattern',
+    }
+    constraints: Optional[Constraints] = None
+    _PARSE_METHOD: ClassVar[str] = 'model_validate'
+
+    def _process_data_in_str(self, data: Dict[str, Any]) -> None:
+        if self.const:
+            # const is removed in pydantic 2.0
+            data.pop('const')
+
+        # unique_items is not supported in pydantic 2.0
+        data.pop('unique_items', None)
+
+
+class ConfigAttribute(NamedTuple):
+    from_: str
+    to: str
+    invert: bool
+
+
+class BaseModel(BaseModelBase):
+    TEMPLATE_FILE_PATH: ClassVar[str] = 'pydantic_v2/BaseModel.jinja2'
+    BASE_CLASS: ClassVar[str] = 'pydantic.BaseModel'
+    CONFIG_ATTRIBUTES: ClassVar[List[ConfigAttribute]] = [
+        ConfigAttribute('allow_population_by_field_name', 'populate_by_name', False),
+        ConfigAttribute('populate_by_name', 'populate_by_name', False),
+        ConfigAttribute('allow_mutation', 'frozen', True),
+        ConfigAttribute('frozen', 'frozen', False),
+    ]
+
+    def __init__(
+        self,
+        *,
+        reference: Reference,
+        fields: List[DataModelFieldBase],
+        decorators: Optional[List[str]] = None,
+        base_classes: Optional[List[Reference]] = None,
+        custom_base_class: Optional[str] = None,
+        custom_template_dir: Optional[Path] = None,
+        extra_template_data: Optional[DefaultDict[str, Any]] = None,
+        path: Optional[Path] = None,
+        description: Optional[str] = None,
+        default: Any = UNDEFINED,
+        nullable: bool = False,
+    ) -> None:
+        super().__init__(
+            reference=reference,
+            fields=fields,
+            decorators=decorators,
+            base_classes=base_classes,
+            custom_base_class=custom_base_class,
+            custom_template_dir=custom_template_dir,
+            extra_template_data=extra_template_data,
+            path=path,
+            description=description,
+            default=default,
+            nullable=nullable,
+        )
+        config_parameters: Dict[str, Any] = {}
+
+        additionalProperties = self.extra_template_data.get('additionalProperties')
+        allow_extra_fields = self.extra_template_data.get('allow_extra_fields')
+        if additionalProperties is not None or allow_extra_fields:
+            config_parameters['extra'] = (
+                "'allow'" if additionalProperties or allow_extra_fields else "'forbid'"
+            )
+
+        for from_, to, invert in self.CONFIG_ATTRIBUTES:
+            if from_ in self.extra_template_data:
+                config_parameters[to] = (
+                    not self.extra_template_data[from_]
+                    if invert
+                    else self.extra_template_data[from_]
+                )
+        for data_type in self.all_data_types:
+            if data_type.is_custom_type:
+                config_parameters['arbitrary_types_allowed'] = True
+                break
+
+        if isinstance(self.extra_template_data.get('config'), dict):
+            for key, value in self.extra_template_data['config'].items():
+                config_parameters[key] = value
+
+        if config_parameters:
+            from datamodel_code_generator.model.pydantic_v2 import ConfigDict
+
+            self.extra_template_data['config'] = ConfigDict.parse_obj(config_parameters)
+            self._additional_imports.append(IMPORT_CONFIG_DICT)
diff --git a/datamodel_code_generator/model/pydantic_v2/imports.py b/datamodel_code_generator/model/pydantic_v2/imports.py
new file mode 100644
index 00000000..ad994691
--- /dev/null
+++ b/datamodel_code_generator/model/pydantic_v2/imports.py
@@ -0,0 +1,3 @@
+from datamodel_code_generator.imports import Import
+
+IMPORT_CONFIG_DICT = Import.from_full_path('pydantic.ConfigDict')
diff --git a/datamodel_code_generator/model/pydantic_v2/root_model.py b/datamodel_code_generator/model/pydantic_v2/root_model.py
new file mode 100644
index 00000000..9aed931a
--- /dev/null
+++ b/datamodel_code_generator/model/pydantic_v2/root_model.py
@@ -0,0 +1,10 @@
+from __future__ import annotations
+
+from typing import ClassVar
+
+from datamodel_code_generator.model.pydantic_v2.base_model import BaseModel
+
+
+class RootModel(BaseModel):
+    TEMPLATE_FILE_PATH: ClassVar[str] = 'pydantic_v2/RootModel.jinja2'
+    BASE_CLASS: ClassVar[str] = 'pydantic.RootModel'
diff --git a/datamodel_code_generator/model/pydantic_v2/types.py b/datamodel_code_generator/model/pydantic_v2/types.py
new file mode 100644
index 00000000..f5c982ec
--- /dev/null
+++ b/datamodel_code_generator/model/pydantic_v2/types.py
@@ -0,0 +1,9 @@
+from __future__ import annotations
+
+from typing import ClassVar
+
+from datamodel_code_generator.model.pydantic import DataTypeManager as _DataTypeManager
+
+
+class DataTypeManager(_DataTypeManager):
+    PATTERN_KEY: ClassVar[str] = 'pattern'
diff --git a/datamodel_code_generator/model/template/pydantic_v2/BaseModel.jinja2 b/datamodel_code_generator/model/template/pydantic_v2/BaseModel.jinja2
new file mode 100644
index 00000000..15a58084
--- /dev/null
+++ b/datamodel_code_generator/model/template/pydantic_v2/BaseModel.jinja2
@@ -0,0 +1,39 @@
+{% for decorator in decorators -%}
+{{ decorator }}
+{% endfor -%}
+class {{ class_name }}({{ base_class }}):{% if comment is defined %}  # {{ comment }}{% endif %}
+{%- if description %}
+    """
+    {{ description | indent(4) }}
+    """
+{%- endif %}
+{%- if not fields and not description %}
+    pass
+{%- endif %}
+{%- if config %}
+{%- filter indent(4) %}
+{% include 'ConfigDict.jinja2' %}
+{%- endfilter %}
+{%- endif %}
+{%- for field in fields -%}
+    {%- if not field.annotated and field.field %}
+    {{ field.name }}: {{ field.type_hint }} = {{ field.field }}
+    {%- else %}
+    {%- if field.annotated %}
+    {{ field.name }}: {{ field.annotated }}
+    {%- else %}
+    {{ field.name }}: {{ field.type_hint }}
+    {%- endif %}
+    {%- if not (field.required or (field.represented_default == 'None' and field.strip_default_none))
+            %} = {{ field.represented_default }}
+    {%- endif -%}
+    {%- endif %}
+    {%- if field.docstring %}
+    """
+    {{ field.docstring | indent(4) }}
+    """
+    {%- endif %}
+{%- for method in methods -%}
+    {{ method }}
+{%- endfor -%}
+{%- endfor -%}
diff --git a/datamodel_code_generator/model/template/pydantic_v2/ConfigDict.jinja2 b/datamodel_code_generator/model/template/pydantic_v2/ConfigDict.jinja2
new file mode 100644
index 00000000..2481e5ca
--- /dev/null
+++ b/datamodel_code_generator/model/template/pydantic_v2/ConfigDict.jinja2
@@ -0,0 +1,5 @@
+model_config = ConfigDict(
+{%- for field_name, value in config.dict(exclude_unset=True).items() %}
+    {{ field_name }}={{ value }},
+{%- endfor %}
+)
diff --git a/datamodel_code_generator/model/template/pydantic_v2/RootModel.jinja2 b/datamodel_code_generator/model/template/pydantic_v2/RootModel.jinja2
new file mode 100644
index 00000000..d17a2d41
--- /dev/null
+++ b/datamodel_code_generator/model/template/pydantic_v2/RootModel.jinja2
@@ -0,0 +1,36 @@
+{% for decorator in decorators -%}
+{{ decorator }}
+{% endfor -%}
+class {{ class_name }}({{ base_class }}):{% if comment is defined %}  # {{ comment }}{% endif %}
+{%- if description %}
+    """
+    {{ description | indent(4) }}
+    """
+{%- endif %}
+{%- if config %}
+{%- filter indent(4) %}
+{% include 'ConfigDict.jinja2' %}
+{%- endfilter %}
+{%- endif %}
+{%- if not fields and not description %}
+    pass
+{%- else %}
+    {%- set field = fields[0] %}
+    {%- if not field.annotated and field.field %}
+    root: {{ field.type_hint }} = {{ field.field }}
+    {%- else %}
+    {%- if field.annotated %}
+    root: {{ field.annotated }}
+    {%- else %}
+    root: {{ field.type_hint }}
+    {%- endif %}
+    {%- if not (field.required or (field.represented_default == 'None' and field.strip_default_none))
+            %} = {{ field.represented_default }}
+    {%- endif -%}
+    {%- endif %}
+    {%- if field.docstring %}
+    """
+    {{ field.docstring | indent(4) }}
+    """
+    {%- endif %}
+{%- endif %}
diff --git a/datamodel_code_generator/parser/base.py b/datamodel_code_generator/parser/base.py
index e55bbcee..28710cf1 100644
--- a/datamodel_code_generator/parser/base.py
+++ b/datamodel_code_generator/parser/base.py
@@ -28,6 +28,7 @@ from pydantic import BaseModel
 from datamodel_code_generator.format import CodeFormatter, PythonVersion
 from datamodel_code_generator.imports import IMPORT_ANNOTATIONS, Import, Imports
 from datamodel_code_generator.model import pydantic as pydantic_model
+from datamodel_code_generator.model import pydantic_v2 as pydantic_v2_model
 from datamodel_code_generator.model.base import (
     ALL_MODEL,
     UNDEFINED,
@@ -37,6 +38,7 @@ from datamodel_code_generator.model.base import (
     DataModelFieldBase,
 )
 from datamodel_code_generator.model.enum import Enum, Member
+from datamodel_code_generator.model.pydantic_v2.base_model import Constraints
 from datamodel_code_generator.parser import DefaultPutDict, LiteralType
 from datamodel_code_generator.reference import ModelResolver, Reference
 from datamodel_code_generator.types import DataType, DataTypeManager, StrictTypes
@@ -686,6 +688,41 @@ class Parser(ABC):
                 )
                 models.remove(model)

+    @classmethod
+    def _create_set_from_list(cls, data_type: DataType) -> Optional[DataType]:
+        if data_type.is_list:
+            new_data_type = data_type.copy()
+            new_data_type.is_list = False
+            new_data_type.is_set = True
+            for data_type_ in new_data_type.data_types:
+                data_type_.parent = new_data_type
+            return new_data_type
+        elif data_type.data_types:  # pragma: no cover
+            for index, nested_data_type in enumerate(data_type.data_types[:]):
+                set_data_type = cls._create_set_from_list(nested_data_type)
+                if set_data_type:  # pragma: no cover
+                    data_type.data_types[index] = set_data_type
+            return data_type
+        return None  # pragma: no cover
+
+    @classmethod
+    def __replace_unique_list_to_set(cls, models: List[DataModel]) -> None:
+        for model in models:
+            for model_field in model.fields:
+                if not isinstance(model_field, pydantic_v2_model.DataModelField):
+                    continue
+
+                if (
+                    not isinstance(model_field.constraints, Constraints)
+                    or not model_field.constraints.unique_items
+                ):
+                    continue
+                set_data_type = cls._create_set_from_list(model_field.data_type)
+                if set_data_type:  # pragma: no cover
+                    model_field.data_type.parent = None
+                    model_field.data_type = set_data_type
+                    set_data_type.parent = model_field
+
     @classmethod
     def __set_reference_default_value_to_field(cls, models: List[DataModel]) -> None:
         for model in models:
@@ -1036,6 +1073,7 @@ class Parser(ABC):
             imports = Imports()
             scoped_model_resolver = ModelResolver()

+            self.__replace_unique_list_to_set(models)
             self.__change_from_import(models, imports, scoped_model_resolver, init)
             self.__extract_inherited_enum(models)
             self.__set_reference_default_value_to_field(models)
diff --git a/datamodel_code_generator/types.py b/datamodel_code_generator/types.py
index 729d224b..3f41d539 100644
--- a/datamodel_code_generator/types.py
+++ b/datamodel_code_generator/types.py
@@ -38,13 +38,16 @@ from datamodel_code_generator.format import PythonVersion
 from datamodel_code_generator.imports import (
     IMPORT_ABC_MAPPING,
     IMPORT_ABC_SEQUENCE,
+    IMPORT_ABC_SET,
     IMPORT_DICT,
+    IMPORT_FROZEN_SET,
     IMPORT_LIST,
     IMPORT_LITERAL,
     IMPORT_LITERAL_BACKPORT,
     IMPORT_MAPPING,
     IMPORT_OPTIONAL,
     IMPORT_SEQUENCE,
+    IMPORT_SET,
     IMPORT_UNION,
     Import,
 )
@@ -75,11 +78,14 @@ NONE = 'None'
 ANY = 'Any'
 LITERAL = 'Literal'
 SEQUENCE = 'Sequence'
+FROZEN_SET = 'FrozenSet'
 MAPPING = 'Mapping'
 DICT = 'Dict'
+SET = 'Set'
 LIST = 'List'
 STANDARD_DICT = 'dict'
 STANDARD_LIST = 'list'
+STANDARD_SET = 'set'
 STR = 'str'

 NOT_REQUIRED = 'NotRequired'
@@ -247,6 +253,7 @@ class DataType(_BaseModel):
     is_optional: bool = False
     is_dict: bool = False
     is_list: bool = False
+    is_set: bool = False
     is_custom_type: bool = False
     literals: List[Union[StrictBool, StrictInt, StrictStr]] = []
     use_standard_collections: bool = False
@@ -269,6 +276,7 @@ class DataType(_BaseModel):
         is_optional: bool = False,
         is_dict: bool = False,
         is_list: bool = False,
+        is_set: bool = False,
         is_custom_type: bool = False,
         strict: bool = False,
         kwargs: Optional[Dict[str, Any]] = None,
@@ -279,6 +287,7 @@ class DataType(_BaseModel):
             is_optional=is_optional,
             is_dict=is_dict,
             is_list=is_list,
+            is_set=is_set,
             is_func=True if kwargs else False,
             is_custom_type=is_custom_type,
             strict=strict,
@@ -363,18 +372,21 @@ class DataType(_BaseModel):
                 imports = (
                     *imports,
                     (self.is_list, IMPORT_ABC_SEQUENCE),
+                    (self.is_set, IMPORT_ABC_SET),
                     (self.is_dict, IMPORT_ABC_MAPPING),
                 )
             else:
                 imports = (
                     *imports,
                     (self.is_list, IMPORT_SEQUENCE),
+                    (self.is_set, IMPORT_FROZEN_SET),
                     (self.is_dict, IMPORT_MAPPING),
                 )
         elif not self.use_standard_collections:
             imports = (
                 *imports,
                 (self.is_list, IMPORT_LIST),
+                (self.is_set, IMPORT_SET),
                 (self.is_dict, IMPORT_DICT),
             )
         for field, import_ in imports:
@@ -452,6 +464,14 @@ class DataType(_BaseModel):
             else:
                 list_ = LIST
             type_ = f'{list_}[{type_}]' if type_ else list_
+        elif self.is_set:
+            if self.use_generic_container:
+                set_ = FROZEN_SET
+            elif self.use_standard_collections:
+                set_ = STANDARD_SET
+            else:
+                set_ = SET
+            type_ = f'{set_}[{type_}]' if type_ else set_
         elif self.is_dict:
             if self.use_generic_container:
                 dict_ = MAPPING
diff --git a/docs/index.md b/docs/index.md
index e5288c2c..fdb00bb3 100644
--- a/docs/index.md
+++ b/docs/index.md
@@ -1,6 +1,6 @@
 # datamodel-code-generator

-This code generator creates [pydantic](https://docs.pydantic.dev/) model, [dataclasses.dataclass](https://docs.python.org/3/library/dataclasses.html) and [typing.TypedDict](https://docs.python.org/3/library/typing.html#typing.TypedDict) from an openapi file and others.
+This code generator creates [pydantic v1 and v2](https://docs.pydantic.dev/) model, [dataclasses.dataclass](https://docs.python.org/3/library/dataclasses.html) and [typing.TypedDict](https://docs.python.org/3/library/typing.html#typing.TypedDict) from an openapi file and others.
 [![Build Status](https://github.com/koxudaxi/datamodel-code-generator/workflows/Test/badge.svg)](https://github.com/koxudaxi/datamodel-code-generator/actions?query=workflow%3ATest)
 [![PyPI version](https://badge.fury.io/py/datamodel-code-generator.svg)](https://pypi.python.org/pypi/datamodel-code-generator)
 [![Conda-forge](https://img.shields.io/conda/v/conda-forge/datamodel-code-generator)](https://anaconda.org/conda-forge/datamodel-code-generator)
@@ -254,7 +254,8 @@ These OSS projects use datamodel-code-generator to generate many models. See the
 -  Python dictionary (it will be converted to JSON Schema)

 ## Supported output types
-- [pydantic](https://docs.pydantic.dev/).BaseModel
+- [pydantic](https://docs.pydantic.dev/1.10/).BaseModel
+- [pydantic_v2](https://docs.pydantic.dev/2.0/).BaseModel
 - [dataclasses.dataclass](https://docs.python.org/3/library/dataclasses.html)
 - [typing.TypedDict](https://docs.python.org/3/library/typing.html#typing.TypedDict)

@@ -293,7 +294,7 @@ usage: datamodel-codegen [-h] [--input INPUT] [--url URL]
                          [--http-headers HTTP_HEADER [HTTP_HEADER ...]]
                          [--http-ignore-tls]
                          [--input-file-type {auto,openapi,jsonschema,json,yaml,dict,csv}]
-                         [--output-model-type {pydantic.BaseModel,dataclasses.dataclass,typing.TypedDict}]
+                         [--output-model-type {pydantic.BaseModel,pydantic_v2.BaseModel,dataclasses.dataclass,typing.TypedDict}]
                          [--openapi-scopes {schemas,paths,tags,parameters} [{schemas,paths,tags,parameters} ...]]
                          [--output OUTPUT] [--base-class BASE_CLASS]
                          [--field-constraints] [--use-annotated]
@@ -344,7 +345,7 @@ options:
                         certificate
   --input-file-type {auto,openapi,jsonschema,json,yaml,dict,csv}
                         Input file type (default: auto)
-  --output-model-type {pydantic.BaseModel,dataclasses.dataclass,typing.TypedDict}
+  --output-model-type {pydantic.BaseModel,pydantic_v2.BaseModel,dataclasses.dataclass,typing.TypedDict}
                         Output model type (default: pydantic.BaseModel)
   --openapi-scopes {schemas,paths,tags,parameters} [{schemas,paths,tags,parameters} ...]
                         Scopes of OpenAPI model generation (default: schemas)
diff --git a/docs/what_is_the_difference_between_v1_and_v2.md b/docs/what_is_the_difference_between_v1_and_v2.md
new file mode 100644
index 00000000..c5905df3
--- /dev/null
+++ b/docs/what_is_the_difference_between_v1_and_v2.md
@@ -0,0 +1,28 @@
+# What is the difference between pydantic v1 and v2 output model? 
+
+## Summary
+datamodel-code-generator supports Pydantic v1 and v2 as output model type.
+
+Pydantic v2 is a major release with many breaking changes. See the migration guide for more information:
+https://docs.pydantic.dev/2.0/migration/
+
+## What's changes in v2 output?
+### `__root__` field (a.k.a [Custom Root Types](https://docs.pydantic.dev/1.10/usage/models/#custom-root-types))
+`__root__` field (a.k.a [Custom Root Types](https://docs.pydantic.dev/1.10/usage/models/#custom-root-types)) is removed in pydantic v2.
+The model is changed to [RootModel](https://docs.pydantic.dev/latest/usage/models/#rootmodel-and-custom-root-types)
+
+### pydantic.Field
+https://docs.pydantic.dev/2.0/migration/#changes-to-pydanticfield
+
+- const -> removed
+- min_items (use min_length instead)
+- max_items (use max_length instead)
+- unique_items -> removed and the list type will be replaced by `typing.Set`. this feature is discussed in https://github.com/pydantic/pydantic-core/issues/296
+- allow_mutation (use frozen instead)
+- regex (use pattern instead)
+
+### Model Config
+- `pydantic.Config` -> `pydantic.ConfigDict` 
+- allow_mutation —> frozen (inverse value for getting same behavior).
+- allow_population_by_field_name → populate_by_name
+
diff --git a/mkdocs.yml b/mkdocs.yml
index df124b8c..eded993e 100644
--- a/mkdocs.yml
+++ b/mkdocs.yml
@@ -20,6 +20,7 @@ nav:
     - Overview: index.md
     - Support data types: supported-data-types.md
     - Usage:
+      - What is the difference between pydantic v1 and v2 output model: what_is_the_difference_between_v1_and_v2.md
       - Generate from OpenAPI: openapi.md
       - Generate from JSON Schema: jsonschema.md
       - Generate from JSON Data: jsondata.md
diff --git a/tests/data/expected/main/allow_extra_fields_pydantic_v2/output.py b/tests/data/expected/main/allow_extra_fields_pydantic_v2/output.py
new file mode 100644
index 00000000..d3b1ebd2
--- /dev/null
+++ b/tests/data/expected/main/allow_extra_fields_pydantic_v2/output.py
@@ -0,0 +1,102 @@
+# generated by datamodel-codegen:
+#   filename:  api.yaml
+#   timestamp: 2019-07-26T00:00:00+00:00
+
+from __future__ import annotations
+
+from typing import List, Optional
+
+from pydantic import AnyUrl, BaseModel, ConfigDict, Field, RootModel
+
+
+class Pet(BaseModel):
+    model_config = ConfigDict(
+        extra='allow',
+    )
+    id: int
+    name: str
+    tag: Optional[str] = None
+
+
+class Pets(RootModel):
+    model_config = ConfigDict(
+        extra='allow',
+    )
+    root: List[Pet]
+
+
+class User(BaseModel):
+    model_config = ConfigDict(
+        extra='allow',
+    )
+    id: int
+    name: str
+    tag: Optional[str] = None
+
+
+class Users(RootModel):
+    model_config = ConfigDict(
+        extra='allow',
+    )
+    root: List[User]
+
+
+class Id(RootModel):
+    model_config = ConfigDict(
+        extra='allow',
+    )
+    root: str
+
+
+class Rules(RootModel):
+    model_config = ConfigDict(
+        extra='allow',
+    )
+    root: List[str]
+
+
+class Error(BaseModel):
+    model_config = ConfigDict(
+        extra='allow',
+    )
+    code: int
+    message: str
+
+
+class Api(BaseModel):
+    model_config = ConfigDict(
+        extra='allow',
+    )
+    apiKey: Optional[str] = Field(
+        None, description='To be used as a dataset parameter value'
+    )
+    apiVersionNumber: Optional[str] = Field(
+        None, description='To be used as a version parameter value'
+    )
+    apiUrl: Optional[AnyUrl] = Field(
+        None, description="The URL describing the dataset's fields"
+    )
+    apiDocumentationUrl: Optional[AnyUrl] = Field(
+        None, description='A URL to the API console for each API'
+    )
+
+
+class Apis(RootModel):
+    model_config = ConfigDict(
+        extra='allow',
+    )
+    root: List[Api]
+
+
+class Event(BaseModel):
+    model_config = ConfigDict(
+        extra='allow',
+    )
+    name: Optional[str] = None
+
+
+class Result(BaseModel):
+    model_config = ConfigDict(
+        extra='allow',
+    )
+    event: Optional[Event] = None
diff --git a/tests/data/expected/main/allow_population_by_field_name_pydantic_v2/output.py b/tests/data/expected/main/allow_population_by_field_name_pydantic_v2/output.py
new file mode 100644
index 00000000..0bb6d407
--- /dev/null
+++ b/tests/data/expected/main/allow_population_by_field_name_pydantic_v2/output.py
@@ -0,0 +1,102 @@
+# generated by datamodel-codegen:
+#   filename:  api.yaml
+#   timestamp: 2019-07-26T00:00:00+00:00
+
+from __future__ import annotations
+
+from typing import List, Optional
+
+from pydantic import AnyUrl, BaseModel, ConfigDict, Field, RootModel
+
+
+class Pet(BaseModel):
+    model_config = ConfigDict(
+        populate_by_name=True,
+    )
+    id: int
+    name: str
+    tag: Optional[str] = None
+
+
+class Pets(RootModel):
+    model_config = ConfigDict(
+        populate_by_name=True,
+    )
+    root: List[Pet]
+
+
+class User(BaseModel):
+    model_config = ConfigDict(
+        populate_by_name=True,
+    )
+    id: int
+    name: str
+    tag: Optional[str] = None
+
+
+class Users(RootModel):
+    model_config = ConfigDict(
+        populate_by_name=True,
+    )
+    root: List[User]
+
+
+class Id(RootModel):
+    model_config = ConfigDict(
+        populate_by_name=True,
+    )
+    root: str
+
+
+class Rules(RootModel):
+    model_config = ConfigDict(
+        populate_by_name=True,
+    )
+    root: List[str]
+
+
+class Error(BaseModel):
+    model_config = ConfigDict(
+        populate_by_name=True,
+    )
+    code: int
+    message: str
+
+
+class Api(BaseModel):
+    model_config = ConfigDict(
+        populate_by_name=True,
+    )
+    apiKey: Optional[str] = Field(
+        None, description='To be used as a dataset parameter value'
+    )
+    apiVersionNumber: Optional[str] = Field(
+        None, description='To be used as a version parameter value'
+    )
+    apiUrl: Optional[AnyUrl] = Field(
+        None, description="The URL describing the dataset's fields"
+    )
+    apiDocumentationUrl: Optional[AnyUrl] = Field(
+        None, description='A URL to the API console for each API'
+    )
+
+
+class Apis(RootModel):
+    model_config = ConfigDict(
+        populate_by_name=True,
+    )
+    root: List[Api]
+
+
+class Event(BaseModel):
+    model_config = ConfigDict(
+        populate_by_name=True,
+    )
+    name: Optional[str] = None
+
+
+class Result(BaseModel):
+    model_config = ConfigDict(
+        populate_by_name=True,
+    )
+    event: Optional[Event] = None
diff --git a/tests/data/expected/main/enable_faux_immutability_pydantic_v2/output.py b/tests/data/expected/main/enable_faux_immutability_pydantic_v2/output.py
new file mode 100644
index 00000000..b760b792
--- /dev/null
+++ b/tests/data/expected/main/enable_faux_immutability_pydantic_v2/output.py
@@ -0,0 +1,102 @@
+# generated by datamodel-codegen:
+#   filename:  api.yaml
+#   timestamp: 2019-07-26T00:00:00+00:00
+
+from __future__ import annotations
+
+from typing import List, Optional
+
+from pydantic import AnyUrl, BaseModel, ConfigDict, Field, RootModel
+
+
+class Pet(BaseModel):
+    model_config = ConfigDict(
+        frozen=True,
+    )
+    id: int
+    name: str
+    tag: Optional[str] = None
+
+
+class Pets(RootModel):
+    model_config = ConfigDict(
+        frozen=True,
+    )
+    root: List[Pet]
+
+
+class User(BaseModel):
+    model_config = ConfigDict(
+        frozen=True,
+    )
+    id: int
+    name: str
+    tag: Optional[str] = None
+
+
+class Users(RootModel):
+    model_config = ConfigDict(
+        frozen=True,
+    )
+    root: List[User]
+
+
+class Id(RootModel):
+    model_config = ConfigDict(
+        frozen=True,
+    )
+    root: str
+
+
+class Rules(RootModel):
+    model_config = ConfigDict(
+        frozen=True,
+    )
+    root: List[str]
+
+
+class Error(BaseModel):
+    model_config = ConfigDict(
+        frozen=True,
+    )
+    code: int
+    message: str
+
+
+class Api(BaseModel):
+    model_config = ConfigDict(
+        frozen=True,
+    )
+    apiKey: Optional[str] = Field(
+        None, description='To be used as a dataset parameter value'
+    )
+    apiVersionNumber: Optional[str] = Field(
+        None, description='To be used as a version parameter value'
+    )
+    apiUrl: Optional[AnyUrl] = Field(
+        None, description="The URL describing the dataset's fields"
+    )
+    apiDocumentationUrl: Optional[AnyUrl] = Field(
+        None, description='A URL to the API console for each API'
+    )
+
+
+class Apis(RootModel):
+    model_config = ConfigDict(
+        frozen=True,
+    )
+    root: List[Api]
+
+
+class Event(BaseModel):
+    model_config = ConfigDict(
+        frozen=True,
+    )
+    name: Optional[str] = None
+
+
+class Result(BaseModel):
+    model_config = ConfigDict(
+        frozen=True,
+    )
+    event: Optional[Event] = None
diff --git a/tests/data/expected/main/main_extra_template_data_config_pydantic_v2/output.py b/tests/data/expected/main/main_extra_template_data_config_pydantic_v2/output.py
new file mode 100644
index 00000000..8d7c7736
--- /dev/null
+++ b/tests/data/expected/main/main_extra_template_data_config_pydantic_v2/output.py
@@ -0,0 +1,72 @@
+# generated by datamodel-codegen:
+#   filename:  api.yaml
+#   timestamp: 1985-10-26T08:21:00+00:00
+
+from __future__ import annotations
+
+from typing import List, Optional
+
+from pydantic import AnyUrl, BaseModel, ConfigDict, Field, RootModel
+
+
+class Pet(BaseModel):  # 1 2, 1 2, this is just a pet
+    model_config = ConfigDict(
+        arbitrary_types_allowed=True,
+    )
+    id: int
+    name: str
+    tag: Optional[str] = None
+
+
+class Pets(RootModel):
+    root: List[Pet]
+
+
+class User(BaseModel):
+    id: int
+    name: str
+    tag: Optional[str] = None
+
+
+class Users(RootModel):
+    root: List[User]
+
+
+class Id(RootModel):
+    root: str
+
+
+class Rules(RootModel):
+    root: List[str]
+
+
+class Error(BaseModel):
+    code: int
+    message: str
+
+
+class Api(BaseModel):
+    apiKey: Optional[str] = Field(
+        None, description='To be used as a dataset parameter value'
+    )
+    apiVersionNumber: Optional[str] = Field(
+        None, description='To be used as a version parameter value'
+    )
+    apiUrl: Optional[AnyUrl] = Field(
+        None, description="The URL describing the dataset's fields"
+    )
+    apiDocumentationUrl: Optional[AnyUrl] = Field(
+        None, description='A URL to the API console for each API'
+    )
+
+
+class Apis(RootModel):
+    root: List[Api]
+
+
+class Event(BaseModel):
+    name: Optional[str] = None
+
+
+class Result(BaseModel):
+    event: Optional[Event] = None
diff --git a/tests/data/expected/main/main_jsonschema_custom_type_path_pydantic_v2/output.py b/tests/data/expected/main/main_jsonschema_custom_type_path_pydantic_v2/output.py
new file mode 100644
index 00000000..acbf7091
--- /dev/null
+++ b/tests/data/expected/main/main_jsonschema_custom_type_path_pydantic_v2/output.py
@@ -0,0 +1,36 @@
+# generated by datamodel-codegen:
+#   filename:  custom_type_path.json
+#   timestamp: 2019-07-26T00:00:00+00:00
+
+from __future__ import annotations
+
+from typing import Optional
+
+from pydantic import BaseModel, ConfigDict, Field, RootModel
+
+from custom import MultipleLineString, SpecialString, TitleString
+from custom.collection.array import Friends
+from custom.special import UpperString
+from custom.special.numbers import Age
+
+
+class Person(BaseModel):
+    model_config = ConfigDict(
+        arbitrary_types_allowed=True,
+    )
+    firstName: Optional[TitleString] = Field(
+        None, description="The person's first name."
+    )
+    lastName: Optional[UpperString] = Field(None, description="The person's last name.")
+    age: Optional[Age] = Field(
+        None, description='Age in years which must be equal to or greater than zero.'
+    )
+    friends: Optional[Friends] = None
+    comment: Optional[MultipleLineString] = None
+
+
+class RootedCustomType(RootModel):
+    model_config = ConfigDict(
+        arbitrary_types_allowed=True,
+    )
+    root: SpecialString
diff --git a/tests/data/expected/main/main_openapi_const_pydantic_v2/output.py b/tests/data/expected/main/main_openapi_const_pydantic_v2/output.py
new file mode 100644
index 00000000..5dffb0c6
--- /dev/null
+++ b/tests/data/expected/main/main_openapi_const_pydantic_v2/output.py
@@ -0,0 +1,12 @@
+# generated by datamodel-codegen:
+#   filename:  const.json
+#   timestamp: 2019-07-26T00:00:00+00:00
+
+from __future__ import annotations
+
+from pydantic import BaseModel
+
+
+class Namespace(BaseModel):
+    apiVersion: str = 'v1'
+    kind: str = 'Namespace'
diff --git a/tests/data/expected/main/main_pattern_pydantic_v2/output.py b/tests/data/expected/main/main_pattern_pydantic_v2/output.py
new file mode 100644
index 00000000..e139bacb
--- /dev/null
+++ b/tests/data/expected/main/main_pattern_pydantic_v2/output.py
@@ -0,0 +1,22 @@
+# generated by datamodel-codegen:
+#   filename:  pattern.json
+#   timestamp: 2019-07-26T00:00:00+00:00
+
+from __future__ import annotations
+
+from typing import Optional
+
+from pydantic import BaseModel, constr
+
+
+class Info(BaseModel):
+    hostName: Optional[
+        constr(
+            pattern=r'^(([a-zA-Z0-9]|[a-zA-Z0-9][a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])\.)*([A-Za-z0-9]|[A-Za-z0-9][A-Za-z0-9\-]{0,61}[A-Za-z0-9])\Z'
+        )
+    ] = None
+    arn: Optional[
+        constr(pattern=r'(^arn:([^:]*):([^:]*):([^:]*):(|\*|[\d]{12}):(.+)$)|^\*$')
+    ] = None
+    tel: Optional[constr(pattern=r'^(\([0-9]{3}\))?[0-9]{3}-[0-9]{4}$')] = None
+    comment: Optional[constr(pattern=r'[^\b\f\n\r\t\\a+.?\'"|()]+$')] = None
diff --git a/tests/data/expected/main/main_pydantic_v2/output.py b/tests/data/expected/main/main_pydantic_v2/output.py
new file mode 100644
index 00000000..00d2724d
--- /dev/null
+++ b/tests/data/expected/main/main_pydantic_v2/output.py
@@ -0,0 +1,69 @@
+# generated by datamodel-codegen:
+#   filename:  api.yaml
+#   timestamp: 2019-07-26T00:00:00+00:00
+
+from __future__ import annotations
+
+from typing import List, Optional
+
+from pydantic import AnyUrl, BaseModel, Field, RootModel
+
+
+class Pet(BaseModel):
+    id: int
+    name: str
+    tag: Optional[str] = None
+
+
+class Pets(RootModel):
+    root: List[Pet]
+
+
+class User(BaseModel):
+    id: int
+    name: str
+    tag: Optional[str] = None
+
+
+class Users(RootModel):
+    root: List[User]
+
+
+class Id(RootModel):
+    root: str
+
+
+class Rules(RootModel):
+    root: List[str]
+
+
+class Error(BaseModel):
+    code: int
+    message: str
+
+
+class Api(BaseModel):
+    apiKey: Optional[str] = Field(
+        None, description='To be used as a dataset parameter value'
+    )
+    apiVersionNumber: Optional[str] = Field(
+        None, description='To be used as a version parameter value'
+    )
+    apiUrl: Optional[AnyUrl] = Field(
+        None, description="The URL describing the dataset's fields"
+    )
+    apiDocumentationUrl: Optional[AnyUrl] = Field(
+        None, description='A URL to the API console for each API'
+    )
+
+
+class Apis(RootModel):
+    root: List[Api]
+
+
+class Event(BaseModel):
+    name: Optional[str] = None
+
+
+class Result(BaseModel):
+    event: Optional[Event] = None
diff --git a/tests/data/expected/main/main_with_field_constraints_pydantic_v2/output.py b/tests/data/expected/main/main_with_field_constraints_pydantic_v2/output.py
new file mode 100644
index 00000000..285ecbf0
--- /dev/null
+++ b/tests/data/expected/main/main_with_field_constraints_pydantic_v2/output.py
@@ -0,0 +1,88 @@
+# generated by datamodel-codegen:
+#   filename:  api_constrained.yaml
+#   timestamp: 2019-07-26T00:00:00+00:00
+
+from __future__ import annotations
+
+from typing import List, Optional, Set, Union
+
+from pydantic import AnyUrl, BaseModel, Field, RootModel
+
+
+class Pet(BaseModel):
+    id: int = Field(..., ge=0, le=9223372036854775807)
+    name: str = Field(..., max_length=256)
+    tag: Optional[str] = Field(None, max_length=64)
+
+
+class Pets(RootModel):
+    root: Set[Pet] = Field(..., max_length=10, min_length=1)
+
+
+class UID(RootModel):
+    root: int = Field(..., ge=0)
+
+
+class Phone(RootModel):
+    root: str = Field(..., min_length=3)
+
+
+class FaxItem(RootModel):
+    root: str = Field(..., min_length=3)
+
+
+class User(BaseModel):
+    id: int = Field(..., ge=0)
+    name: str = Field(..., max_length=256)
+    tag: Optional[str] = Field(None, max_length=64)
+    uid: UID
+    phones: Optional[List[Phone]] = Field(None, max_length=10)
+    fax: Optional[List[FaxItem]] = None
+    height: Optional[Union[int, float]] = Field(None, ge=1.0, le=300.0)
+    weight: Optional[Union[float, int]] = Field(None, ge=1.0, le=1000.0)
+    age: Optional[int] = Field(None, gt=0, le=200)
+    rating: Optional[float] = Field(None, gt=0.0, le=5.0)
+
+
+class Users(RootModel):
+    root: List[User]
+
+
+class Id(RootModel):
+    root: str
+
+
+class Rules(RootModel):
+    root: List[str]
+
+
+class Error(BaseModel):
+    code: int
+    message: str
+
+
+class Api(BaseModel):
+    apiKey: Optional[str] = Field(
+        None, description='To be used as a dataset parameter value'
+    )
+    apiVersionNumber: Optional[str] = Field(
+        None, description='To be used as a version parameter value'
+    )
+    apiUrl: Optional[AnyUrl] = Field(
+        None, description="The URL describing the dataset's fields"
+    )
+    apiDocumentationUrl: Optional[AnyUrl] = Field(
+        None, description='A URL to the API console for each API'
+    )
+
+
+class Apis(RootModel):
+    root: List[Api]
+
+
+class Event(BaseModel):
+    name: Optional[str] = None
+
+
+class Result(BaseModel):
+    event: Optional[Event] = None
diff --git a/tests/data/expected/main/main_with_field_constraints_pydantic_v2_use_generic_container_types/output.py b/tests/data/expected/main/main_with_field_constraints_pydantic_v2_use_generic_container_types/output.py
new file mode 100644
index 00000000..72728575
--- /dev/null
+++ b/tests/data/expected/main/main_with_field_constraints_pydantic_v2_use_generic_container_types/output.py
@@ -0,0 +1,88 @@
+# generated by datamodel-codegen:
+#   filename:  api_constrained.yaml
+#   timestamp: 2019-07-26T00:00:00+00:00
+
+from __future__ import annotations
+
+from typing import FrozenSet, Optional, Sequence, Union
+
+from pydantic import AnyUrl, BaseModel, Field, RootModel
+
+
+class Pet(BaseModel):
+    id: int = Field(..., ge=0, le=9223372036854775807)
+    name: str = Field(..., max_length=256)
+    tag: Optional[str] = Field(None, max_length=64)
+
+
+class Pets(RootModel):
+    root: FrozenSet[Pet] = Field(..., max_length=10, min_length=1)
+
+
+class UID(RootModel):
+    root: int = Field(..., ge=0)
+
+
+class Phone(RootModel):
+    root: str = Field(..., min_length=3)
+
+
+class FaxItem(RootModel):
+    root: str = Field(..., min_length=3)
+
+
+class User(BaseModel):
+    id: int = Field(..., ge=0)
+    name: str = Field(..., max_length=256)
+    tag: Optional[str] = Field(None, max_length=64)
+    uid: UID
+    phones: Optional[Sequence[Phone]] = Field(None, max_length=10)
+    fax: Optional[Sequence[FaxItem]] = None
+    height: Optional[Union[int, float]] = Field(None, ge=1.0, le=300.0)
+    weight: Optional[Union[float, int]] = Field(None, ge=1.0, le=1000.0)
+    age: Optional[int] = Field(None, gt=0, le=200)
+    rating: Optional[float] = Field(None, gt=0.0, le=5.0)
+
+
+class Users(RootModel):
+    root: Sequence[User]
+
+
+class Id(RootModel):
+    root: str
+
+
+class Rules(RootModel):
+    root: Sequence[str]
+
+
+class Error(BaseModel):
+    code: int
+    message: str
+
+
+class Api(BaseModel):
+    apiKey: Optional[str] = Field(
+        None, description='To be used as a dataset parameter value'
+    )
+    apiVersionNumber: Optional[str] = Field(
+        None, description='To be used as a version parameter value'
+    )
+    apiUrl: Optional[AnyUrl] = Field(
+        None, description="The URL describing the dataset's fields"
+    )
+    apiDocumentationUrl: Optional[AnyUrl] = Field(
+        None, description='A URL to the API console for each API'
+    )
+
+
+class Apis(RootModel):
+    root: Sequence[Api]
+
+
+class Event(BaseModel):
+    name: Optional[str] = None
+
+
+class Result(BaseModel):
+    event: Optional[Event] = None
diff --git a/tests/data/expected/main/main_with_field_constraints_pydantic_v2_use_standard_collections/output.py b/tests/data/expected/main/main_with_field_constraints_pydantic_v2_use_standard_collections/output.py
new file mode 100644
index 00000000..c24a769e
--- /dev/null
+++ b/tests/data/expected/main/main_with_field_constraints_pydantic_v2_use_standard_collections/output.py
@@ -0,0 +1,88 @@
+# generated by datamodel-codegen:
+#   filename:  api_constrained.yaml
+#   timestamp: 2019-07-26T00:00:00+00:00
+
+from __future__ import annotations
+
+from typing import Optional, Union
+
+from pydantic import AnyUrl, BaseModel, Field, RootModel
+
+
+class Pet(BaseModel):
+    id: int = Field(..., ge=0, le=9223372036854775807)
+    name: str = Field(..., max_length=256)
+    tag: Optional[str] = Field(None, max_length=64)
+
+
+class Pets(RootModel):
+    root: set[Pet] = Field(..., max_length=10, min_length=1)
+
+
+class UID(RootModel):
+    root: int = Field(..., ge=0)
+
+
+class Phone(RootModel):
+    root: str = Field(..., min_length=3)
+
+
+class FaxItem(RootModel):
+    root: str = Field(..., min_length=3)
+
+
+class User(BaseModel):
+    id: int = Field(..., ge=0)
+    name: str = Field(..., max_length=256)
+    tag: Optional[str] = Field(None, max_length=64)
+    uid: UID
+    phones: Optional[list[Phone]] = Field(None, max_length=10)
+    fax: Optional[list[FaxItem]] = None
+    height: Optional[Union[int, float]] = Field(None, ge=1.0, le=300.0)
+    weight: Optional[Union[float, int]] = Field(None, ge=1.0, le=1000.0)
+    age: Optional[int] = Field(None, gt=0, le=200)
+    rating: Optional[float] = Field(None, gt=0.0, le=5.0)
+
+
+class Users(RootModel):
+    root: list[User]
+
+
+class Id(RootModel):
+    root: str
+
+
+class Rules(RootModel):
+    root: list[str]
+
+
+class Error(BaseModel):
+    code: int
+    message: str
+
+
+class Api(BaseModel):
+    apiKey: Optional[str] = Field(
+        None, description='To be used as a dataset parameter value'
+    )
+    apiVersionNumber: Optional[str] = Field(
+        None, description='To be used as a version parameter value'
+    )
+    apiUrl: Optional[AnyUrl] = Field(
+        None, description="The URL describing the dataset's fields"
+    )
+    apiDocumentationUrl: Optional[AnyUrl] = Field(
+        None, description='A URL to the API console for each API'
+    )
+
+
+class Apis(RootModel):
+    root: list[Api]
+
+
+class Event(BaseModel):
+    name: Optional[str] = None
+
+
+class Result(BaseModel):
+    event: Optional[Event] = None
diff --git a/tests/data/expected/main/main_without_field_constraints_pydantic_v2/output.py b/tests/data/expected/main/main_without_field_constraints_pydantic_v2/output.py
new file mode 100644
index 00000000..b24dd256
--- /dev/null
+++ b/tests/data/expected/main/main_without_field_constraints_pydantic_v2/output.py
@@ -0,0 +1,84 @@
+# generated by datamodel-codegen:
+#   filename:  api_constrained.yaml
+#   timestamp: 2019-07-26T00:00:00+00:00
+
+from __future__ import annotations
+
+from typing import List, Optional, Set, Union
+
+from pydantic import AnyUrl, BaseModel, Field, RootModel, confloat, conint, constr
+
+
+class Pet(BaseModel):
+    id: conint(ge=0, le=9223372036854775807)
+    name: constr(max_length=256)
+    tag: Optional[constr(max_length=64)] = None
+
+
+class Pets(RootModel):
+    root: Set[Pet] = Field(..., max_length=10, min_length=1)
+
+
+class UID(RootModel):
+    root: conint(ge=0)
+
+
+class Phone(RootModel):
+    root: constr(min_length=3)
+
+
+class User(BaseModel):
+    id: conint(ge=0)
+    name: constr(max_length=256)
+    tag: Optional[constr(max_length=64)] = None
+    uid: UID
+    phones: Optional[List[Phone]] = Field(None, max_length=10)
+    fax: Optional[List[constr(min_length=3)]] = None
+    height: Optional[Union[conint(ge=1, le=300), confloat(ge=1.0, le=300.0)]] = None
+    weight: Optional[Union[confloat(ge=1.0, le=1000.0), conint(ge=1, le=1000)]] = None
+    age: Optional[conint(le=200, gt=0)] = None
+    rating: Optional[confloat(le=5.0, gt=0.0)] = None
+
+
+class Users(RootModel):
+    root: List[User]
+
+
+class Id(RootModel):
+    root: str
+
+
+class Rules(RootModel):
+    root: List[str]
+
+
+class Error(BaseModel):
+    code: int
+    message: str
+
+
+class Api(BaseModel):
+    apiKey: Optional[str] = Field(
+        None, description='To be used as a dataset parameter value'
+    )
+    apiVersionNumber: Optional[str] = Field(
+        None, description='To be used as a version parameter value'
+    )
+    apiUrl: Optional[AnyUrl] = Field(
+        None, description="The URL describing the dataset's fields"
+    )
+    apiDocumentationUrl: Optional[AnyUrl] = Field(
+        None, description='A URL to the API console for each API'
+    )
+
+
+class Apis(RootModel):
+    root: List[Api]
+
+
+class Event(BaseModel):
+    name: Optional[str] = None
+
+
+class Result(BaseModel):
+    event: Optional[Event] = None
diff --git a/tests/test_main.py b/tests/test_main.py
index 1237680e..71d5b187 100644
--- a/tests/test_main.py
+++ b/tests/test_main.py
@@ -551,7 +551,22 @@ def test_main_no_file(capsys: CaptureFixture) -> None:
     assert captured.err == inferred_message.format('openapi') + '\n'


-def test_main_extra_template_data_config(capsys: CaptureFixture) -> None:
+@pytest.mark.parametrize(
+    'output_model,expected_output',
+    [
+        (
+            'pydantic.BaseModel',
+            'main_extra_template_data_config',
+        ),
+        (
+            'pydantic_v2.BaseModel',
+            'main_extra_template_data_config_pydantic_v2',
+        ),
+    ],
+)
+def test_main_extra_template_data_config(
+    capsys: CaptureFixture, output_model, expected_output
+) -> None:
     """Test main function with custom config data in extra template."""

     input_filename = OPEN_API_DATA_PATH / 'api.yaml'
@@ -564,15 +579,14 @@ def test_main_extra_template_data_config(capsys: CaptureFixture) -> None:
                 str(input_filename),
                 '--extra-template-data',
                 str(extra_template_data),
+                '--output-model',
+                output_model,
             ]
         )

     captured = capsys.readouterr()
     assert (
-        captured.out
-        == (
-            EXPECTED_MAIN_PATH / 'main_extra_template_data_config' / 'output.py'
-        ).read_text()
+        captured.out == (EXPECTED_MAIN_PATH / expected_output / 'output.py').read_text()
     )
     assert captured.err == inferred_message.format('openapi') + '\n'

@@ -765,8 +779,27 @@ def test_validation_failed():
         )


+@pytest.mark.parametrize(
+    'output_model,expected_output, args',
+    [
+        ('pydantic.BaseModel', 'main_with_field_constraints', []),
+        ('pydantic_v2.BaseModel', 'main_with_field_constraints_pydantic_v2', []),
+        (
+            'pydantic_v2.BaseModel',
+            'main_with_field_constraints_pydantic_v2_use_generic_container_types',
+            ['--use-generic-container-types'],
+        ),
+        (
+            'pydantic_v2.BaseModel',
+            'main_with_field_constraints_pydantic_v2_use_standard_collections',
+            [
+                '--use-standard-collections',
+            ],
+        ),
+    ],
+)
 @freeze_time('2019-07-26')
-def test_main_with_field_constraints():
+def test_main_with_field_constraints(output_model, expected_output, args):
     with TemporaryDirectory() as output_dir:
         output_file: Path = Path(output_dir) / 'output.py'
         return_code: Exit = main(
@@ -776,19 +809,33 @@ def test_main_with_field_constraints():
                 '--output',
                 str(output_file),
                 '--field-constraints',
+                '--output-model-type',
+                output_model,
+                *args,
             ]
         )
         assert return_code == Exit.OK
         assert (
             output_file.read_text()
-            == (
-                EXPECTED_MAIN_PATH / 'main_with_field_constraints' / 'output.py'
-            ).read_text()
+            == (EXPECTED_MAIN_PATH / expected_output / 'output.py').read_text()
         )


+@pytest.mark.parametrize(
+    'output_model,expected_output',
+    [
+        (
+            'pydantic.BaseModel',
+            'main_without_field_constraints',
+        ),
+        (
+            'pydantic_v2.BaseModel',
+            'main_without_field_constraints_pydantic_v2',
+        ),
+    ],
+)
 @freeze_time('2019-07-26')
-def test_main_without_field_constraints():
+def test_main_without_field_constraints(output_model, expected_output):
     with TemporaryDirectory() as output_dir:
         output_file: Path = Path(output_dir) / 'output.py'
         return_code: Exit = main(
@@ -797,14 +844,14 @@ def test_main_without_field_constraints():
                 str(OPEN_API_DATA_PATH / 'api_constrained.yaml'),
                 '--output',
                 str(output_file),
+                '--output-model-type',
+                output_model,
             ]
         )
         assert return_code == Exit.OK
         assert (
             output_file.read_text()
-            == (
-                EXPECTED_MAIN_PATH / 'main_without_field_constraints' / 'output.py'
-            ).read_text()
+            == (EXPECTED_MAIN_PATH / expected_output / 'output.py').read_text()
         )


@@ -960,8 +1007,21 @@ def test_enable_version_header():
         )


+@pytest.mark.parametrize(
+    'output_model,expected_output',
+    [
+        (
+            'pydantic.BaseModel',
+            'allow_population_by_field_name',
+        ),
+        (
+            'pydantic_v2.BaseModel',
+            'allow_population_by_field_name_pydantic_v2',
+        ),
+    ],
+)
 @freeze_time('2019-07-26')
-def test_allow_population_by_field_name():
+def test_allow_population_by_field_name(output_model, expected_output):
     with TemporaryDirectory() as output_dir:
         output_file: Path = Path(output_dir) / 'output.py'
         return_code: Exit = main(
@@ -971,19 +1031,32 @@ def test_allow_population_by_field_name():
                 '--output',
                 str(output_file),
                 '--allow-population-by-field-name',
+                '--output-model-type',
+                output_model,
             ]
         )
         assert return_code == Exit.OK
         assert (
             output_file.read_text()
-            == (
-                EXPECTED_MAIN_PATH / 'allow_population_by_field_name' / 'output.py'
-            ).read_text()
+            == (EXPECTED_MAIN_PATH / expected_output / 'output.py').read_text()
         )


+@pytest.mark.parametrize(
+    'output_model,expected_output',
+    [
+        (
+            'pydantic.BaseModel',
+            'allow_extra_fields',
+        ),
+        (
+            'pydantic_v2.BaseModel',
+            'allow_extra_fields_pydantic_v2',
+        ),
+    ],
+)
 @freeze_time('2019-07-26')
-def test_allow_extra_fields():
+def test_allow_extra_fields(output_model, expected_output):
     with TemporaryDirectory() as output_dir:
         output_file: Path = Path(output_dir) / 'output.py'
         return_code: Exit = main(
@@ -993,17 +1066,32 @@ def test_allow_extra_fields():
                 '--output',
                 str(output_file),
                 '--allow-extra-fields',
+                '--output-model-type',
+                output_model,
             ]
         )
         assert return_code == Exit.OK
         assert (
             output_file.read_text()
-            == (EXPECTED_MAIN_PATH / 'allow_extra_fields' / 'output.py').read_text()
+            == (EXPECTED_MAIN_PATH / expected_output / 'output.py').read_text()
         )


+@pytest.mark.parametrize(
+    'output_model,expected_output',
+    [
+        (
+            'pydantic.BaseModel',
+            'enable_faux_immutability',
+        ),
+        (
+            'pydantic_v2.BaseModel',
+            'enable_faux_immutability_pydantic_v2',
+        ),
+    ],
+)
 @freeze_time('2019-07-26')
-def test_enable_faux_immutability():
+def test_enable_faux_immutability(output_model, expected_output):
     with TemporaryDirectory() as output_dir:
         output_file: Path = Path(output_dir) / 'output.py'
         return_code: Exit = main(
@@ -1013,14 +1101,14 @@ def test_enable_faux_immutability():
                 '--output',
                 str(output_file),
                 '--enable-faux-immutability',
+                '--output-model-type',
+                output_model,
             ]
         )
         assert return_code == Exit.OK
         assert (
             output_file.read_text()
-            == (
-                EXPECTED_MAIN_PATH / 'enable_faux_immutability' / 'output.py'
-            ).read_text()
+            == (EXPECTED_MAIN_PATH / expected_output / 'output.py').read_text()
         )


@@ -2512,8 +2600,21 @@ def test_main_openapi_nullable_strict_nullable():
         )


+@pytest.mark.parametrize(
+    'output_model,expected_output',
+    [
+        (
+            'pydantic.BaseModel',
+            'main_pattern',
+        ),
+        (
+            'pydantic_v2.BaseModel',
+            'main_pattern_pydantic_v2',
+        ),
+    ],
+)
 @freeze_time('2019-07-26')
-def test_main_openapi_pattern():
+def test_main_openapi_pattern(output_model, expected_output):
     with TemporaryDirectory() as output_dir:
         output_file: Path = Path(output_dir) / 'output.py'
         return_code: Exit = main(
@@ -2524,11 +2625,13 @@ def test_main_openapi_pattern():
                 str(output_file),
                 '--input-file-type',
                 'openapi',
+                '--output-model-type',
+                output_model,
             ]
         )
         assert return_code == Exit.OK
         assert output_file.read_text() == (
-            EXPECTED_MAIN_PATH / 'main_pattern' / 'output.py'
+            EXPECTED_MAIN_PATH / expected_output / 'output.py'
         ).read_text().replace('pattern.json', 'pattern.yaml')


@@ -3488,8 +3591,21 @@ def test_main_jsonschema_field_extras():
     not isort.__version__.startswith('4.'),
     reason="isort 5.x don't sort pydantic modules",
 )
+@pytest.mark.parametrize(
+    'output_model,expected_output',
+    [
+        (
+            'pydantic.BaseModel',
+            'main_jsonschema_custom_type_path',
+        ),
+        (
+            'pydantic_v2.BaseModel',
+            'main_jsonschema_custom_type_path_pydantic_v2',
+        ),
+    ],
+)
 @freeze_time('2019-07-26')
-def test_main_jsonschema_custom_type_path():
+def test_main_jsonschema_custom_type_path(output_model, expected_output):
     with TemporaryDirectory() as output_dir:
         output_file: Path = Path(output_dir) / 'output.py'
         return_code: Exit = main(
@@ -3500,14 +3616,14 @@ def test_main_jsonschema_custom_type_path():
                 str(output_file),
                 '--input-file-type',
                 'jsonschema',
+                '--output-model',
+                output_model,
             ]
         )
         assert return_code == Exit.OK
         assert (
             output_file.read_text()
-            == (
-                EXPECTED_MAIN_PATH / 'main_jsonschema_custom_type_path' / 'output.py'
-            ).read_text()
+            == (EXPECTED_MAIN_PATH / expected_output / 'output.py').read_text()
         )


@@ -4320,8 +4436,21 @@ def test_main_jsonschema_nullable_object():
         )


+@pytest.mark.parametrize(
+    'output_model,expected_output',
+    [
+        (
+            'pydantic.BaseModel',
+            'main_openapi_const',
+        ),
+        (
+            'pydantic_v2.BaseModel',
+            'main_openapi_const_pydantic_v2',
+        ),
+    ],
+)
 @freeze_time('2019-07-26')
-def test_main_openapi_const():
+def test_main_openapi_const(output_model, expected_output):
     with TemporaryDirectory() as output_dir:
         output_file: Path = Path(output_dir) / 'output.py'
         return_code: Exit = main(
@@ -4332,12 +4461,14 @@ def test_main_openapi_const():
                 str(output_file),
                 '--input-file-type',
                 'openapi',
+                '--output-model',
+                output_model,
             ]
         )
         assert return_code == Exit.OK
         assert (
             output_file.read_text()
-            == (EXPECTED_MAIN_PATH / 'main_openapi_const' / 'output.py').read_text()
+            == (EXPECTED_MAIN_PATH / expected_output / 'output.py').read_text()
         )


@@ -5272,3 +5403,24 @@ def test_main_custom_file_header_duplicate_options(capsys):
             captured.err
             == '`--custom_file_header_path` can not be used with `--custom_file_header`.\n'
         )
+
+
+@freeze_time('2019-07-26')
+def test_main_pydantic_v2():
+    with TemporaryDirectory() as output_dir:
+        output_file: Path = Path(output_dir) / 'output.py'
+        return_code: Exit = main(
+            [
+                '--input',
+                str(OPEN_API_DATA_PATH / 'api.yaml'),
+                '--output',
+                str(output_file),
+                '--output-model-type',
+                'pydantic_v2.BaseModel',
+            ]
+        )
+        assert return_code == Exit.OK
+        assert (
+            output_file.read_text()
+            == (EXPECTED_MAIN_PATH / 'main_pydantic_v2' / 'output.py').read_text()
+        )

        __SOLUTION__

        cd /workspace/datamodel-code-generator

        git apply --verbose /tmp/solution_patch.diff 2>&1 || \
        patch --fuzz=5 -p1 -i /tmp/solution_patch.diff 2>&1
