import pytest
import sys
from llama_index.llm_predictor.mock import MockLLMPredictor
from llama_index.indices.prompt_helper import PromptHelper
from llama_index.text_splitter import SentenceSplitter, TokenTextSplitter
from llama_index.node_parser import SimpleNodeParser

def test_mock_llm_predictor_is_pydantic():
    """Test that MockLLMPredictor is a Pydantic model by calling .dict()."""
    predictor = MockLLMPredictor()
    # Pydantic models have a .dict() method
    assert hasattr(predictor, "dict"), "MockLLMPredictor should have .dict() method (Pydantic)"
    data = predictor.dict()
    assert "max_tokens" in data

def test_prompt_helper_is_pydantic():
    """Test that PromptHelper is a Pydantic model."""
    helper = PromptHelper()
    assert hasattr(helper, "dict"), "PromptHelper should have .dict() method (Pydantic)"
    data = helper.dict()
    assert "context_window" in data
    assert "num_output" in data

def test_sentence_splitter_is_pydantic():
    """Test that SentenceSplitter is a Pydantic model."""
    splitter = SentenceSplitter()
    assert hasattr(splitter, "dict"), "SentenceSplitter should have .dict() method (Pydantic)"
    data = splitter.dict()
    assert "chunk_size" in data

def test_token_text_splitter_is_pydantic():
    """Test that TokenTextSplitter is a Pydantic model."""
    splitter = TokenTextSplitter()
    assert hasattr(splitter, "dict"), "TokenTextSplitter should have .dict() method (Pydantic)"
    data = splitter.dict()
    assert "chunk_size" in data

def test_simple_node_parser_is_pydantic():
    """Test that SimpleNodeParser is a Pydantic model."""
    # SimpleNodeParser might require text_splitter
    ts = TokenTextSplitter()
    try:
        parser = SimpleNodeParser(text_splitter=ts)
    except TypeError:
        parser = SimpleNodeParser()

    assert hasattr(parser, "dict"), "SimpleNodeParser should have .dict() method (Pydantic)"
    data = parser.dict()
    assert "include_metadata" in data

if __name__ == "__main__":
    sys.exit(pytest.main(["-v", __file__]))