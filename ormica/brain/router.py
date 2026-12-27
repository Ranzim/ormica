"""Router — picks a Brain for a given Node."""
from __future__ import annotations

import logging
from typing import Optional

from ormica.arbor import Node

from .protocol import Brain

_logger = logging.getLogger(__name__)


class Router:
    """Resolve a Node to a Brain by name, then role, then default.

    Useful when different agents should use different models — e.g., a
    cheap mock for scouts and a powerful Claude for executive nodes.

    Pass ``routes=`` as a single dict of name-or-role → Brain mappings.
    At run time the lookup tries name first, then role, then default.
    Use ``by_name=`` / ``by_role=`` if you need to be explicit about which
    keys are names and which are roles.
    """

    def __init__(
        self,
        default: Brain,
        *,
        routes: Optional[dict[str, Brain]] = None,
        by_role: Optional[dict[str, Brain]] = None,
        by_name: Optional[dict[str, Brain]] = None,
    ) -> None:
        if routes is not None and (by_name is not None or by_role is not None):
            raise ValueError("Use either routes= or by_name=/by_role=, not both")
        self.default = default
        self.by_role: dict[str, Brain] = dict(by_role or {})
        self.by_name: dict[str, Brain] = dict(by_name or {})
        self._routes: dict[str, Brain] = dict(routes or {})

    def for_node(self, node: Node) -> Brain:
        if node.name in self.by_name:
            return self.by_name[node.name]
        if node.role and node.role in self.by_role:
            return self.by_role[node.role]
        # routes= keys are tried as name first, then role
        if node.name in self._routes:
            return self._routes[node.name]
        if node.role and node.role in self._routes:
            return self._routes[node.role]
        return self.default

    def warn_unmatched(self, tree) -> None:
        """Log a warning for every route key that matches no node in *tree*.

        Called automatically at the start of each run. A typo like ``"slaes"``
        silently falls through to the default brain without this check.
        """
        known_names = {n.name for n in tree.walk()}
        known_roles = {n.role for n in tree.walk() if n.role}
        known = known_names | known_roles
        all_keys = set(self.by_name) | set(self.by_role) | set(self._routes)
        for key in sorted(all_keys):
            if key not in known:
                _logger.warning(
                    "Router: route %r matches no current agent name or role "
                    "(typo? or the agent is spawned later during the run)",
                    key,
                )
