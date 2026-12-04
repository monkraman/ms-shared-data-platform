"""Named permissions and the roles that grant them.

Endpoints never check roles directly; they ask for a permission with
``require_permission("...")``. Each screen adds the permissions it needs here
(modules will register their own, for example ``epr.filing.submit``).
"""

from __future__ import annotations

from app.platform.models import TenantRole


class Perm:
    # Platform-wide (SuperAdmin) permissions
    PLATFORM_TENANTS_READ = "platform.tenants.read"
    PLATFORM_TENANTS_MANAGE = "platform.tenants.manage"
    PLATFORM_AUDIT_READ = "platform.audit.read"
    PLATFORM_USERS_MANAGE = "platform.users.manage"
    PLATFORM_DATAPOINTS_READ = "platform.datapoints.read"  # screen 3
    PLATFORM_DATAPOINTS_MANAGE = "platform.datapoints.manage"  # screen 3 admin CRUD
    PLATFORM_RULES_MANAGE = "platform.rules.manage"  # screen 6
    PLATFORM_REGIMES_MANAGE = "platform.regimes.manage"  # regimes, rate sets and FX (P0-4)

    # Tenant permissions
    WORKSPACE_READ = "workspace.read"
    JOBS_READ = "jobs.read"
    AUDIT_READ = "audit.read"
    USERS_MANAGE = "users.manage"
    PRODUCTS_READ = "products.read"  # screen 4
    PRODUCTS_MANAGE = "products.manage"
    IMPORTS_MANAGE = "imports.manage"  # screen 5
    GAPS_READ = "gaps.read"  # screen 7
    GAPS_RESOLVE = "gaps.resolve"
    DATA_READ = "data.read"  # screen 8
    COMPLIANCE_READ = "compliance.read"  # screen 12: EPR results, PPWR declarations
    ACTIONS_MANAGE = "actions.manage"  # screen 14: action items from recommendations
    SETTINGS_MANAGE = "settings.manage"  # workspace settings such as the horizon lead time

    # Powers: actions only some user types may take (the Traces frontend's `access.js` POWERS).
    DOCS_SIGN = "docs.sign"  # sign and issue DoCs, send DoCs, publish passports
    DATASET_APPROVE = "dataset.approve"  # lock the dataset and approve the fee
    FILINGS_SUBMIT = "filings.submit"  # submit filings
    DATA_WRITEBACK = "data.writeback"  # sync now, write corrections back to source systems
    ESTIMATES_ACCEPT = "estimates.accept"  # accept estimates, approve or dismiss data pending approval
    REQUESTS_SEND = "requests.send"  # send vendor forms and data requests
    SCENARIOS_MODEL = "scenarios.model"  # build and save scenarios
    REPORTS_DOWNLOAD = "reports.download"  # download reports and exports (including the RPD file)
    DOCS_DOWNLOAD = "docs.download"  # download DoCs
    SOURCES_APPLY = "sources.apply"  # send the data sources form and apply its answers
    CONNECTIONS_MANAGE = "connections.manage"  # connect systems (Snowflake, Trace One, ERP, PLM)
    ADMINS_MANAGE = "admins.manage"  # add or remove org admins and admins

    # Modules a workspace subscribes to (its "plug-ins"); every member of the workspace gets them.
    MODULE_EPR = "module.epr"
    MODULE_PPWR = "module.ppwr"
    MODULE_DPP = "module.dpp"
    MODULE_LCA = "module.lca"


MODULES = ("EPR", "PPWR", "DPP", "LCA")


def module_permission(module: str) -> str:
    return f"module.{module.lower()}"


PLATFORM_ADMIN_PERMISSIONS: frozenset[str] = frozenset(
    {
        Perm.PLATFORM_TENANTS_READ,
        Perm.PLATFORM_TENANTS_MANAGE,
        Perm.PLATFORM_AUDIT_READ,
        Perm.PLATFORM_USERS_MANAGE,
        Perm.PLATFORM_DATAPOINTS_READ,
        Perm.PLATFORM_DATAPOINTS_MANAGE,
        Perm.PLATFORM_RULES_MANAGE,
        Perm.PLATFORM_REGIMES_MANAGE,
    }
)

_READ = {Perm.WORKSPACE_READ, Perm.PRODUCTS_READ, Perm.GAPS_READ, Perm.DATA_READ, Perm.COMPLIANCE_READ}
_WORK = _READ | {Perm.JOBS_READ, Perm.PRODUCTS_MANAGE, Perm.IMPORTS_MANAGE, Perm.GAPS_RESOLVE, Perm.ACTIONS_MANAGE}

# Powers by user type, as the client agreed them (Traces `access.js` POWERS: Super admin, Admin, Manager, Viewer).
_MANAGER_POWERS = {Perm.DATA_WRITEBACK, Perm.ESTIMATES_ACCEPT, Perm.REQUESTS_SEND, Perm.REPORTS_DOWNLOAD}
_ADMIN_POWERS = _MANAGER_POWERS | {
    Perm.DOCS_SIGN,
    Perm.DATASET_APPROVE,
    Perm.FILINGS_SUBMIT,
    Perm.SCENARIOS_MODEL,
    Perm.DOCS_DOWNLOAD,
    Perm.SOURCES_APPLY,
}
_ALL_POWERS = _ADMIN_POWERS | {Perm.CONNECTIONS_MANAGE, Perm.ADMINS_MANAGE}

# Role → Traces user type: org_admin = Super admin, admin = Admin, analyst = Manager, viewer = Viewer.
# Consultants (Monk Spaces) work as Admins and also connect the client's systems when setting it up.
TENANT_ROLE_PERMISSIONS: dict[TenantRole, frozenset[str]] = {
    TenantRole.ORG_ADMIN: frozenset(_WORK | _ALL_POWERS | {Perm.AUDIT_READ, Perm.USERS_MANAGE, Perm.SETTINGS_MANAGE}),
    TenantRole.ADMIN: frozenset(_WORK | _ADMIN_POWERS | {Perm.AUDIT_READ, Perm.USERS_MANAGE, Perm.SETTINGS_MANAGE}),
    TenantRole.CONSULTANT: frozenset(
        _WORK | _ADMIN_POWERS | {Perm.CONNECTIONS_MANAGE, Perm.AUDIT_READ, Perm.SETTINGS_MANAGE}
    ),
    TenantRole.ANALYST: frozenset(_WORK | _MANAGER_POWERS),
    TenantRole.VIEWER: frozenset(_READ),
}

# Roles only someone with ``admins.manage`` may give, change or take away.
ADMIN_ROLES = frozenset({TenantRole.ORG_ADMIN, TenantRole.ADMIN})

# The Traces frontend's name for each role.
ACCESS_LEVEL: dict[TenantRole, str] = {
    TenantRole.ORG_ADMIN: "Super admin",
    TenantRole.ADMIN: "Admin",
    TenantRole.CONSULTANT: "Admin",
    TenantRole.ANALYST: "Manager",
    TenantRole.VIEWER: "Viewer",
}

ALL_TENANT_PERMISSIONS: frozenset[str] = frozenset().union(*TENANT_ROLE_PERMISSIONS.values())


def permissions_for(
    *,
    is_platform_admin: bool,
    tenant_role: TenantRole | None,
    has_tenant: bool,
    modules: tuple[str, ...] | list[str] = (),
) -> frozenset[str]:
    """What a user may do in a workspace: their role's permissions plus the workspace's modules
    (all modules when the workspace has none set, as before modules were chosen)."""
    perms: set[str] = set()
    if is_platform_admin:
        perms |= PLATFORM_ADMIN_PERMISSIONS
        if has_tenant:
            # A platform admin working inside a workspace may do what its org admin can.
            perms |= ALL_TENANT_PERMISSIONS
    if tenant_role is not None:
        perms |= TENANT_ROLE_PERMISSIONS.get(tenant_role, frozenset())
    if has_tenant and perms:
        perms |= {module_permission(m) for m in (modules or MODULES)}
    return frozenset(perms)
