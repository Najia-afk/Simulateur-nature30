"""Single source of truth for role -> permission grants.

The API enforces these grants on every request and exposes them read-only through /api/v1/roles,
so the screens never invent a permission. Who holds a role is managed in Keycloak, not here.
"""

PERMISSIONS = {
    "projection:read": "Consulter les projections et les effectifs",
    "scenario:create": "Créer un scénario (brouillon)",
    "scenario:submit": "Soumettre ses propres brouillons",
    "scenario:decide": "Approuver ou refuser un scénario",
    "reconciliation:publish": "Publier une sélection de scénarios",
    "reconciliation:read": "Consulter l'historique des publications",
    "salary:read": "Voir les salaires et coûts individuels (son département pour un responsable)",
    "roster:import": "Importer un roster Golden validé",
    "identity:simulate": "Simuler un compte de démonstration (mode démo)",
}

SCOPE_LABELS = {"all": "tous les départements", "department": "son département"}

ROLES = {
    "manager": {
        "label": "Responsable de département",
        "grants": {"projection:read": "department", "scenario:create": "department",
                   "scenario:submit": "department", "salary:read": "department"},
    },
    "hr": {
        "label": "Ressources humaines",
        "grants": {"projection:read": "all", "reconciliation:read": "all", "salary:read": "all",
                   "roster:import": "all"},
    },
    "finance": {
        "label": "Finance",
        "grants": {"projection:read": "all", "scenario:decide": "all", "reconciliation:publish": "all",
                   "reconciliation:read": "all", "salary:read": "all"},
    },
    "admin": {
        "label": "Administrateur de la démo",
        "grants": {"identity:simulate": "all"},
    },
}

# Rules enforced in code that no grant can override.
INVARIANTS = (
    "Une personne Finance ne décide jamais de son propre scénario.",
    "Un responsable ne soumet que les brouillons dont il est l'auteur.",
    "Seuls les scénarios approuvés peuvent être publiés ; la publication remplace le jeu publié.",
    "Seul le rôle RH peut importer un roster Golden validé via l'API.",
    "Le rôle administrateur n'a aucun accès métier par lui-même : en mode démo uniquement, il peut simuler un compte, ce qui est journalisé.",
)


def scope_label(permission, scope):
    return "comptes de démonstration" if permission == "identity:simulate" else SCOPE_LABELS[scope]


def effective_scope(roles, permission, department_id=None):
    """Widest scope granted by any of the roles: 'all', 'department' or None."""
    best = None
    for role in roles:
        scope = ROLES.get(role, {}).get("grants", {}).get(permission)
        if scope == "all":
            return "all"
        if scope == "department" and department_id is not None:
            best = "department"
    return best
