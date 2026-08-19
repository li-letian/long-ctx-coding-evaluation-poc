import pytest
import warnings
from fastapi_login import LoginManager

def test_no_pydantic_deprecation_warnings(recwarn):
    """
    Test that initializing LoginManager does not emit Pydantic deprecation warnings.
    This test is expected to FAIL on the codebase before the fix (when running with Pydantic V2),
    and PASS after the fix.
    """
    warnings.simplefilter("always")
    
    secret = "secret"
    # The initialization triggers the warnings in the buggy version
    manager = LoginManager(secret, token_url="/auth/token")
    
    # Filter for relevant warnings
    relevant_warnings = []
    for warning in recwarn:
        msg = str(warning.message)
        # Check for known Pydantic V2 deprecation messages
        if "Pydantic V1 style" in msg or "parse_obj_as" in msg or "validator" in msg:
             relevant_warnings.append(msg)
             
    if relevant_warnings:
        pytest.fail(f"Caught Pydantic deprecation warnings: {relevant_warnings}")

def test_login_manager_attributes():
    """
    Ensure LoginManager is initialized correctly.
    """
    secret = "secret"
    manager = LoginManager(secret, token_url="/auth/token")
    # LoginManager stores token_url as tokenUrl
    assert manager.tokenUrl == "/auth/token"
    assert manager.algorithm == "HS256"

if __name__ == "__main__":
    import sys
    sys.exit(pytest.main(["-v", __file__]))