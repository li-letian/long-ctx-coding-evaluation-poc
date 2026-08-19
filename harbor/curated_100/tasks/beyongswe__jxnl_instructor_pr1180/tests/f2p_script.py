import pytest
import tomllib
from packaging.specifiers import SpecifierSet
from packaging.version import Version
import os
import sys

PYPROJECT_PATH = "pyproject.toml"

def get_jiter_constraint():
    assert os.path.exists(PYPROJECT_PATH), "pyproject.toml not found"
    with open(PYPROJECT_PATH, "rb") as f:
        data = tomllib.load(f)
    
    dependencies = data.get("tool", {}).get("poetry", {}).get("dependencies", {})
    return dependencies.get("jiter")

def test_jiter_constraint_exists():
    constraint = get_jiter_constraint()
    assert constraint is not None, "jiter dependency is missing from pyproject.toml"

def test_jiter_constraint_min_version():
    """
    Ensure the jiter dependency constraint forbids versions older than 0.6.1.
    The PR aims to fix issues by requiring >=0.6.1.
    Old constraint was >=0.5,<0.7.
    New constraint is >=0.6.1,<0.7.
    """
    constraint = get_jiter_constraint()
    specifiers = SpecifierSet(constraint)
    
    # Versions that were allowed before but should be forbidden now
    # 0.5.0 was allowed in >=0.5,<0.7
    # 0.6.0 was allowed in >=0.5,<0.7
    forbidden_versions = ["0.5.0", "0.6.0"]
    
    for v in forbidden_versions:
        assert Version(v) not in specifiers, f"Version {v} should be forbidden by constraint '{constraint}'"

def test_jiter_constraint_allows_target_version():
    """
    Ensure the jiter dependency constraint allows the target version 0.6.1.
    """
    constraint = get_jiter_constraint()
    specifiers = SpecifierSet(constraint)
    
    allowed_versions = ["0.6.1"]
    
    for v in allowed_versions:
        assert Version(v) in specifiers, f"Version {v} should be allowed by constraint '{constraint}'"

if __name__ == "__main__":
    sys.exit(pytest.main(["-v", __file__]))