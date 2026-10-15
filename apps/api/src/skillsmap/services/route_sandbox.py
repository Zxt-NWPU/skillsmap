"""Business import bridge for the pure, offline focus-slot planner."""
from skillsmap.integrations.member_b_algorithm import _modules

_modules()
from skillsmap_algorithms.planning.focus_slots import DEFAULT_CONSTRAINTS, route

__all__ = ['DEFAULT_CONSTRAINTS','route']
