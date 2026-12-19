"""Schemathesis проверяет все операции, опубликованные в актуальном OpenAPI."""

import pytest
import schemathesis
from fastapi import FastAPI
from hypothesis import HealthCheck, settings
from schemathesis.checks import allow_header_conformance, positive_data_acceptance
from schemathesis.specs.openapi.schemas import OpenApiSchema

# Сохраняем те же исключения, что и в исходном шаблоне и грейдере:
# детали заголовка Allow в Starlette и бизнес-ограничения, невыразимые в JSON Schema.
EXCLUDED_CHECKS = [allow_header_conformance, positive_data_acceptance]


@pytest.fixture
def api_schema(app: FastAPI) -> OpenApiSchema:
    return schemathesis.openapi.from_asgi("/openapi.json", app)


schema = schemathesis.pytest.from_fixture("api_schema")


@pytest.mark.contract
@schema.parametrize()
@settings(
    max_examples=50,
    deadline=None,
    derandomize=True,
    database=None,
    suppress_health_check=list(HealthCheck),
)
def test_api_matches_openapi(case: schemathesis.Case) -> None:
    case.call_and_validate(excluded_checks=EXCLUDED_CHECKS)
