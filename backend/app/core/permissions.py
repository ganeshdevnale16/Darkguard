"""Permission catalogue and the 13 default roles (blueprint section 4).

Roles marked with `ASSIGNED_ONLY` permissions only act on resources explicitly
assigned to them (membership.assigned_asset_ids or finding.assigned_to).
"""

P = [
    "dashboard.view", "org.create", "org.edit", "org.deactivate",
    "asset.create", "asset.delete", "marketplace.connect",
    "scan.start", "scan.schedule", "scan.cancel",
    "finding.view", "finding.verify", "finding.reject", "finding.assign", "finding.legal_assess",
    "remediation.update", "remediation.approve", "finding.close", "finding.close_critical",
    "report.export", "evidence.access", "user.manage", "role.manage", "audit.view",
    "subscription.manage", "integration.configure", "rules.manage", "apikey.manage", "ai.configure",
    "checklist.manage", "checklist.review", "checklist.contribute",
]
PERMISSIONS = frozenset(P)

# Owners run the organisation but do not record legal assessments or close critical findings (blueprint section 4).
ALL_ORG = [p for p in P if p not in {"rules.manage", "finding.legal_assess", "finding.close_critical"}]

ROLES: dict[str, dict] = {
    "org_owner": {"name": "Organization Owner", "perms": ALL_ORG + ["rules.manage"]},
    "org_admin": {"name": "Organization Admin", "perms": [
        "dashboard.view", "org.edit", "asset.create", "asset.delete", "marketplace.connect", "scan.start",
        "scan.schedule", "scan.cancel", "finding.view", "report.export", "user.manage", "role.manage",
        "audit.view", "integration.configure", "apikey.manage", "ai.configure"]},
    "compliance_head": {"name": "Compliance Head", "perms": [
        "checklist.manage", "checklist.review", "checklist.contribute",
        "dashboard.view", "asset.create", "asset.delete", "marketplace.connect", "scan.start", "scan.schedule",
        "scan.cancel", "finding.view", "finding.verify", "finding.reject", "finding.assign", "remediation.update",
        "remediation.approve", "finding.close", "finding.close_critical", "report.export", "evidence.access",
        "audit.view", "rules.manage", "ai.configure"]},
    "compliance_manager": {"name": "Compliance Manager", "perms": [
        "checklist.manage", "checklist.review", "checklist.contribute",
        "dashboard.view", "asset.create", "scan.start", "scan.schedule", "scan.cancel", "finding.view",
        "finding.verify", "finding.reject", "finding.assign", "remediation.update", "remediation.approve",
        "finding.close", "report.export", "evidence.access"]},
    "compliance_analyst": {"name": "Compliance Analyst", "perms": [
        "checklist.manage", "checklist.review", "checklist.contribute",
        "dashboard.view", "scan.start", "scan.cancel", "finding.view", "finding.verify", "finding.reject",
        "report.export", "evidence.access"]},
    "auditor": {"name": "Auditor", "perms": [
        "dashboard.view", "finding.view", "report.export", "evidence.access", "audit.view"]},
    "legal_reviewer": {"name": "Legal Reviewer", "perms": [
        "checklist.review", "checklist.contribute",
        "dashboard.view", "finding.view", "finding.verify", "finding.reject", "finding.legal_assess",
        "report.export", "evidence.access"]},
    "product_manager": {"name": "Product Manager", "perms": [
        "checklist.contribute",
        "dashboard.view", "asset.create", "scan.start", "finding.view", "remediation.update", "evidence.access"]},
    "remediation_owner": {"name": "Remediation Owner", "assigned_only": True, "perms": [
        "checklist.contribute",
        "dashboard.view", "scan.start", "finding.view", "remediation.update", "evidence.access"]},
    "viewer": {"name": "Read-Only Viewer", "perms": ["dashboard.view", "finding.view"]},
    "external_consultant": {"name": "External Consultant", "assigned_only": True, "perms": [
        "checklist.manage", "checklist.review", "checklist.contribute",
        "dashboard.view", "org.create", "asset.create", "scan.start", "scan.schedule", "scan.cancel",
        "finding.view", "finding.verify", "report.export", "evidence.access"]},
}

PLATFORM_ROLES = {"super_admin": "Super Admin", "platform_admin": "Platform Admin"}


def permissions_for(role_codes: list[str]) -> set[str]:
    perms: set[str] = set()
    for code in role_codes:
        perms.update(ROLES.get(code, {}).get("perms", []))
    return perms


def is_assigned_only(role_codes: list[str]) -> bool:
    """True when every role the member holds is assigned-only."""
    return bool(role_codes) and all(ROLES.get(c, {}).get("assigned_only") for c in role_codes)
