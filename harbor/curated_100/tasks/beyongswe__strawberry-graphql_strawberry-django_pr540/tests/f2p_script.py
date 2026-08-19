import pytest
import strawberry
from strawberry_django.optimizer import DjangoOptimizerExtension
import strawberry_django
from tests.projects.models import Milestone, Issue, Project
from django.db import DEFAULT_DB_ALIAS, connections
from django.test.utils import CaptureQueriesContext
import contextlib
import sys

# Define types
@strawberry_django.type(Issue)
class IssueType:
    id: strawberry.auto
    name: strawberry.auto
    kind: strawberry.auto

@strawberry_django.type(Milestone)
class MilestoneType:
    id: strawberry.auto
    name: strawberry.auto
    # This is the key part: enabling pagination or filters on nested field
    issues: list[IssueType] = strawberry_django.field(pagination=True)

@strawberry.type
class Query:
    milestones: list[MilestoneType] = strawberry_django.field()

schema = strawberry.Schema(query=Query, extensions=[DjangoOptimizerExtension()])

@contextlib.contextmanager
def assert_optimized_pagination_queries(n: int):
    with CaptureQueriesContext(connection=connections[DEFAULT_DB_ALIAS]) as ctx:
        yield
    executed = len(ctx)
    queries = [q['sql'] for q in ctx.captured_queries]
    
    # Assert query count (should be small constant)
    assert executed <= n, f"{executed} queries executed, {n} expected. Queries: {queries}"
    
    # Check for Window function usage logic to confirm optimization.
    # The fix introduces 'apply_window_pagination' which generates SQL with ROW_NUMBER()
    # or similar window functions when pagination is used on nested fields.
    if n > 0 and executed > 1:
         has_window = any("ROW_NUMBER" in q or "RANK" in q for q in queries)
         assert has_window, "Expected optimized query using Window functions, but got standard fetch (or no window usage)."

@pytest.fixture
def data(db):
    p = Project.objects.create(name="P1")
    m1 = Milestone.objects.create(name="M1", project=p)
    m2 = Milestone.objects.create(name="M2", project=p)
    
    # Add issues to m1
    Issue.objects.create(name="Issue 1", milestone=m1, kind="b")
    Issue.objects.create(name="Issue 2", milestone=m1, kind="f")
    Issue.objects.create(name="Issue 3", milestone=m1, kind="b")
    
    # Add issues to m2
    Issue.objects.create(name="Issue 4", milestone=m2, kind="b")
    Issue.objects.create(name="Issue 5", milestone=m2, kind="f")
    return [m1, m2]

@pytest.mark.django_db
def test_nested_optimization_with_pagination(data):
    query = """
        query {
            milestones {
                name
                issues(pagination: { limit: 2 }) {
                    name
                }
            }
        }
    """
    
    with assert_optimized_pagination_queries(2):
        result = schema.execute_sync(query)
        assert result.errors is None
        assert len(result.data["milestones"]) == 2
        assert len(result.data["milestones"][0]["issues"]) == 2
        assert len(result.data["milestones"][1]["issues"]) == 2

if __name__ == "__main__":
    sys.exit(pytest.main(["-v", __file__]))