"""Smoke test: importa toda API que FS1 muestra en código o pantalla."""

import importlib
import inspect
import pkgutil
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.sse import EventSourceResponse, ServerSentEvent
from openai import AsyncOpenAI
from pydantic import BaseModel, field_validator

import criba_intake
from criba_intake.domain.models import CandidateProfile


def test_all_course_modules_import() -> None:
    names = [module.name for module in pkgutil.walk_packages(criba_intake.__path__, criba_intake.__name__ + ".")]
    for name in names:
        importlib.import_module(name)
    assert names


def test_taught_public_apis_are_available() -> None:
    assert FastAPI and Depends and EventSourceResponse and ServerSentEvent
    assert AsyncOpenAI and BaseModel and field_validator and Annotated
    profile = CandidateProfile.model_validate(
        {
            "full_name": "Diana Ortiz",
            "email": "diana.ortiz@example.com",
            "phone": "+1-202-555-0101",
            "location": "Austin, TX",
            "current_title": "Operations Analyst",
            "years_experience": 5,
            "skills": ["Python"],
        }
    )
    assert profile.model_dump()["full_name"] == "Diana Ortiz"


def test_openai_provider_teaches_responses_parse_and_stream() -> None:
    source = (Path(inspect.getfile(criba_intake)).parent / "providers" / "openai_provider.py").read_text(encoding="utf-8")
    assert ".responses.parse(" in source
    assert ".responses.stream(" in source
    assert '"detail": "low"' in source
