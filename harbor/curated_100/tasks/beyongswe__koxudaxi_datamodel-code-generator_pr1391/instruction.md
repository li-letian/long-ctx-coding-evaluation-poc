# Generated models are incompatible with Pydantic v2

## Description
Pydantic v2 has been released recently. Currently, the generator produces code that appears to be compatible only with Pydantic v1. When users generate models for a project running Pydantic v2, the resulting code fails to import or validate correctly due to incompatibility with the new version.

## Reproduction Script
```python
from datamodel_code_generator import generate

# A schema using a regex pattern constraint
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

# Generate code (defaults to Pydantic v1 output)
output_code = generate(schema, input_file_type='jsonschema')

# Check the output for v1-specific arguments that fail in v2
if "regex=" in output_code:
    print("Failure: Output uses 'regex' which is removed in Pydantic v2 Field")
    print(output_code)
```

## Actual Behavior
The generated code uses syntax and arguments that raise errors in Pydantic v2.

## Expected Behavior
The tool should be able to generate Pydantic v2 compliant code.

The repository is at `/workspace/datamodel-code-generator`, checked out at commit `a284c997392acf7191689b2f6e80994280724db1`.