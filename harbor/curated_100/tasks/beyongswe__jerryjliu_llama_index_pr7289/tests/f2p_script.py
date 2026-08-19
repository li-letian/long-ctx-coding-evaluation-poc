import pytest
import json
import os
from typing import Optional
from pydantic import BaseModel, ValidationError
from llama_index.llms.openai import OpenAI
from llama_index.embeddings.openai import OpenAIEmbedding

# Ensure we have a fake API key so we don't hit "no api key" errors during init validation
os.environ["OPENAI_API_KEY"] = "sk-fake-key-for-testing"

def test_openai_llm_is_pydantic():
    """Test that OpenAI LLM inherits from Pydantic BaseModel."""
    llm = OpenAI(api_key="sk-fake")
    assert isinstance(llm, BaseModel)

def test_openai_llm_serialization():
    """Test that OpenAI LLM can be serialized to JSON."""
    llm = OpenAI(model="gpt-3.5-turbo", max_tokens=100, api_key="sk-fake")
    # .json() is a Pydantic method
    json_str = llm.json()
    data = json.loads(json_str)
    assert data["model"] == "gpt-3.5-turbo"
    assert data["max_tokens"] == 100

def test_openai_llm_validation_coercion():
    """Test that Pydantic coerces compatible types (str -> int)."""
    # Before PR: max_tokens remains "123" (str)
    # After PR: max_tokens becomes 123 (int) via Pydantic coercion
    llm = OpenAI(max_tokens="123", api_key="sk-fake")
    assert llm.max_tokens == 123
    assert isinstance(llm.max_tokens, int)

def test_openai_llm_validation_error():
    """Test that invalid types raise ValidationError."""
    # Before PR: No error raised, self.max_tokens set to "not-an-int"
    # After PR: ValidationError raised
    with pytest.raises(ValidationError):
        OpenAI(max_tokens="not-an-int", api_key="sk-fake")

def test_openai_embedding_is_pydantic():
    """Test that OpenAIEmbedding inherits from Pydantic BaseModel."""
    embed = OpenAIEmbedding(api_key="sk-fake")
    assert isinstance(embed, BaseModel)

def test_openai_embedding_serialization():
    """Test that OpenAIEmbedding can be serialized to JSON."""
    embed = OpenAIEmbedding(model="text-embedding-ada-002", embed_batch_size=10, api_key="sk-fake")
    json_str = embed.json()
    data = json.loads(json_str)
    # BaseEmbedding defines model_name
    assert data["model_name"] == "text-embedding-ada-002"
    assert data["embed_batch_size"] == 10

def test_openai_embedding_validation_coercion():
    """Test that Pydantic coerces compatible types for Embeddings."""
    embed = OpenAIEmbedding(embed_batch_size="42", api_key="sk-fake")
    assert embed.embed_batch_size == 42
    assert isinstance(embed.embed_batch_size, int)

if __name__ == "__main__":
    import sys
    sys.exit(pytest.main(["-v", __file__]))