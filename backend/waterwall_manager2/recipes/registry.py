"""Fixed first-party recipe registry; user input never selects an import path."""
from __future__ import annotations

from types import MappingProxyType

from .tcp_encrypted_forward import GOAL_ID, RECIPE_ID, build_tcp_encrypted_forward

RECIPES = MappingProxyType({RECIPE_ID: build_tcp_encrypted_forward})
GOAL_RECIPES = MappingProxyType({GOAL_ID: (RECIPE_ID,)})


def resolve_goal(goal_id: str) -> tuple[str, ...]:
    """Return the allowlisted recipe IDs for a known user goal."""
    return GOAL_RECIPES.get(goal_id, ())


def build_recipe(recipe_id: str, request: dict) -> dict:
    """Build only a recipe already present in the static registry."""
    builder = RECIPES.get(recipe_id)
    if builder is None:
        return {
            "ok": False,
            "recipe": {"id": recipe_id, "version": None},
            "configs": None,
            "errors": [{
                "field": "recipe_id",
                "code": "unsupported_recipe",
                "message": "This recipe is not supported in the current release.",
            }],
            "warnings": [],
        }
    return builder(request)
