from app.database.models import PolicyRule

POLICY_RULES = [
    {
        "role": "admin",
        "action": "*",
        "resource": "*",
        "effect": "ALLOW"
    },
    {
        "role": "analyst",
        "action": "read",
        "resource": "reports",
        "effect": "ALLOW"
    },
    {
        "role": "analyst",
        "action": "create",
        "resource": "reports",
        "effect": "ALLOW"
    },
    {
        "role": "viewer",
        "action": "read",
        "resource": "reports",
        "effect": "ALLOW"
    },
    {
        "role": "viewer",
        "action": "delete",
        "resource": "reports",
        "effect": "DENY"
    }
]

def evaluate_policy(role: str, action: str, resource: str, rules=(), count=1) -> dict:
    """
    Agent'in işlem yetkisini kontrol eder.
    """

    role = role.strip().lower()
    action = action.strip().lower()
    resource = resource.strip().lower()

    matched_rules = []

    for rule in [*POLICY_RULES, *rules]:
        if count < rule.get("min_count", 1):
            continue
        role_matches = rule["role"] == "*" or rule["role"] == role
        action_matches = rule["action"] == "*" or rule["action"] == action
        resource_matches = rule["resource"] == "*" or rule["resource"] == resource

        if role_matches and action_matches and resource_matches:
            matched_rules.append(rule)

    # Eşleşen kural yoksa varsayılan olarak reddet.
    if not matched_rules:
        return{
            "decision": "DENY",
            "reason": "No matching policy rule. Default deny applied."
        }

    # Çakışan kurallarda DENY önceliklidir.
    if any(rule["effect"] == "DENY" for rule in matched_rules):
        return{
            "decision": "DENY",
            "reason": "A matching deny rule was found."
        }

    return{
        "decision": "ALLOW",
        "reason": "A matching allow rule was found."
    }


def check_request(db, agent, request):
    rules = db.query(PolicyRule).filter_by(enabled=True).all()
    count = 1
    if request.resource.strip().lower() in ("orders", "customers"):
        count = request.context.get("count", 1)
    return evaluate_policy(
        agent.role, request.action, request.resource,
        rules=[vars(rule) for rule in rules],
        count=count
    )
