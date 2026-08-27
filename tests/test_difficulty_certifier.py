"""Tests for difficulty-certifier helpers (graph-distance fallback, complexity)."""

from extractor.difficulty_certifier import DifficultyCertifier


class TestFilenameBasedGraphDistance:
    def call(self, tests, touched):
        return DifficultyCertifier._filename_based_graph_distance(set(tests), set(touched))

    def test_test_prefix_match(self):
        assert self.call(["tests/test_parser.py"], ["src/parser.py"]) == 1

    def test_suffix_match(self):
        assert self.call(["spec/engine_spec.rb"], ["lib/engine.rb"]) == 1
        assert self.call(["foo_test.go"], ["pkg/foo.go"]) == 1

    def test_java_style_test_class(self):
        assert self.call(["src/test/ParserTest.java"], ["src/main/Parser.java"]) == 1

    def test_unrelated_returns_none(self):
        assert self.call(["tests/test_views.py"], ["src/models.py"]) is None

    def test_empty_inputs(self):
        assert self.call([], ["a.py"]) is None
        assert self.call(["test_a.py"], []) is None

    def test_basename_only_test_marker_returns_none(self):
        # stripping "test" leaves nothing -> must not produce a bogus match
        assert self.call(["tests/test.py"], ["src/anything.py"]) is None


class TestCyclomaticComplexity:
    def call(self, code, path):
        return DifficultyCertifier._estimate_cyclomatic_complexity(code, path)

    def test_empty_code_is_one(self):
        assert self.call("", "x.py") == 1
        assert self.call("   \n", "x.py") == 1

    def test_linear_python_is_one(self):
        assert self.call("x = 1\ny = x + 2\n", "x.py") == 1

    def test_python_branches_counted(self):
        code = (
            "def f(x):\n"
            "    if x > 0:\n"
            "        return 1\n"
            "    elif x == 0:\n"
            "        return 0\n"
            "    for i in range(3):\n"
            "        print(i)\n"
            "    return -1\n"
        )
        # 1 + if + elif(If) + for
        assert self.call(code, "x.py") == 4

    def test_python_boolop_and_comprehension(self):
        code = "def f(a, b):\n    return [i for i in a if i and b]\n"
        # 1 + comprehension (1) + BoolOp "and" (2 values -> +1);
        # the comprehension filter "if" is not an ast.If node.
        assert self.call(code, "x.py") == 3

    def test_python_syntax_error_falls_back(self):
        # broken Python still yields a heuristic score instead of crashing
        assert self.call("def broken(:\n    if x\n", "x.py") >= 1

    def test_javascript_heuristic(self):
        code = "function f(x) { if (x && x.ok) { return 1; } return 0; }\n"
        # 1 + if + &&
        assert self.call(code, "x.ts") == 3
