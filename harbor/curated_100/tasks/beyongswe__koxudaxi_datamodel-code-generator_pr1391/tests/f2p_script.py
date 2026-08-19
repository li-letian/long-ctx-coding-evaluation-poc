import pytest
import sys
from datamodel_code_generator import generate, DataModelType, InputFileType

def get_v2_type():
    try:
        return DataModelType.PydanticV2BaseModel
    except AttributeError:
        pytest.fail("DataModelType.PydanticV2BaseModel is not available")

def test_pydantic_v2_availability():
    """Check if Pydantic V2 is available as an output model type."""
    if not hasattr(DataModelType, 'PydanticV2BaseModel'):
        pytest.fail("DataModelType.PydanticV2BaseModel is not available")

def test_pydantic_v2_regex_replacement(capsys):
    """Check if regex is replaced by pattern in Pydantic V2."""
    schema = """
    {
      "type": "object",
      "properties": {
        "code": {
          "type": "string",
          "pattern": "^[A-Z]{3}$"
        }
      }
    }
    """
    generate(
        schema,
        input_file_type=InputFileType.JsonSchema,
        output_model_type=get_v2_type()
    )
    captured = capsys.readouterr()
    output = captured.out
    
    # Assert pattern is used and regex is not
    assert "pattern=r'^[A-Z]{3}$'" in output or 'pattern=r"^[A-Z]{3}$"' in output
    assert "regex=" not in output

def test_pydantic_v2_config_dict(capsys):
    """Check if ConfigDict is used instead of Config class."""
    schema = """
    {
      "type": "object",
      "properties": {
        "name": {"type": "string"}
      },
      "additionalProperties": true
    }
    """
    generate(
        schema,
        input_file_type=InputFileType.JsonSchema,
        output_model_type=get_v2_type(),
        allow_extra_fields=True
    )
    captured = capsys.readouterr()
    output = captured.out
    
    assert "ConfigDict" in output
    assert "model_config = ConfigDict(" in output
    assert "extra='allow'" in output
    assert "class Config:" not in output

def test_pydantic_v2_root_model(capsys):
    """Check if RootModel logic is applied (root field instead of __root__)."""
    schema = """
    {
      "type": "array",
      "items": {"type": "string"}
    }
    """
    generate(
        schema,
        input_file_type=InputFileType.JsonSchema,
        output_model_type=get_v2_type()
    )
    captured = capsys.readouterr()
    output = captured.out
    
    # In V2, it uses 'root' instead of '__root__'
    assert "root: List[str]" in output or "root: List[str]" in output
    assert "__root__" not in output

def test_pydantic_v2_field_constraints_renaming(capsys):
    """Check renaming of minItems/maxItems to min_length/max_length."""
    schema = """
    {
      "type": "object",
      "properties": {
        "tags": {
          "type": "array",
          "items": { "type": "string" },
          "minItems": 1,
          "maxItems": 5
        }
      }
    }
    """
    generate(
        schema,
        input_file_type=InputFileType.JsonSchema,
        output_model_type=get_v2_type(),
        field_constraints=True
    )
    captured = capsys.readouterr()
    output = captured.out
    
    assert "min_length=1" in output
    assert "max_length=5" in output
    assert "min_items" not in output
    assert "max_items" not in output

def test_pydantic_v2_const_removal(capsys):
    """Check that const argument is removed/handled."""
    schema = """
    {
        "type": "object",
        "properties": {
            "country": {
                "const": "US"
            }
        }
    }
    """
    generate(
        schema,
        input_file_type=InputFileType.JsonSchema,
        output_model_type=get_v2_type()
    )
    captured = capsys.readouterr()
    output = captured.out
    
    assert "const=" not in output

if __name__ == "__main__":
    sys.exit(pytest.main(["-v", __file__]))