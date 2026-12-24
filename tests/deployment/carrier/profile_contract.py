# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/deployment/carrier/profile_contract.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 3.1.0
#   updated: 2026-12-24

"""What the hosted Memory profile must say, beyond what the l9-deploy schema allows.

The l9-deploy v2 schema admits any target. Memory's profile admits one: the C1
host rebuilt on 2026-12-23, the Memory hostname through a Caddy site l9-deploy
manages, loopback 8200, authenticated HTTP over one required PostgreSQL.
``violations`` names every departure from that, so a negative test can prove
each one is caught.

ADR-100: the hosted door is Auth0 OAuth only; signed-agent HMAC and static
bearer are not hosted doors and not fallbacks. The profile pins the package's
OAuth mode (ADR-102) and the issuer where a stored value cannot override them;
the subject grants and actor bindings (ADR-103) are operator data that arrive
only in the rendered runtime.env (issue #108).

The secret-store project is resolved by exact slug, and the deploy user is
l9-deploy's non-root ``l9deploy``.

The database is a dedicated PostgreSQL 16 container on C1's ``l9-runtime``
Docker network with no published host port (operator decision 2026-11-13), so
its name resolves only on that network. It and Neo4j are declared as host
prerequisites, because the host starts with an empty disk and nobody logs in to
it: ``_prerequisite_violations`` pins what the release and the data load expect
to find there. ``_data_plane_violations`` pins what
follows from that: the probe and the dump run where the name resolves, the DSN
is read only from the running release container and never reaches the profile
or a command line, the dump comes from one pinned PostgreSQL 16 image rather
than the host's unpinned client, it lands where ``l9-backup-verify`` expects
it, and the restore test never touches the live database.

``operations`` are the only commands anybody can run inside the release
container (l9-deploy ADR 0023, ADR-075): ``_operation_violations`` keeps them the
package's own command line, with the namespace a caller names as the whole
grant, no schedule but the one dry run, and no apply without a named backup.

The schema is a pinned, unmodified copy of Quantum-L9/l9-deploy@e840d95
(``tests/fixtures/l9_deploy_v2``); l9-deploy remains its owner.
"""

from __future__ import annotations

import json
import re
from itertools import pairwise
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from l9_graphite_memory.authz.org_namespace import ORG_NAMESPACE
from l9_graphite_memory.version import PACKAGE_VERSION

ROOT = Path(__file__).resolve().parents[3]
PROFILE = ROOT / ".l9" / "deployment.yaml"
SCHEMAS = ROOT / "tests" / "fixtures" / "l9_deploy_v2"
SCHEMA_SOURCE = "Quantum-L9/l9-deploy@e840d95d46646d2282fbc38b3734d9a01a478b1f"
SCHEMA_DIGESTS = {
    "deployment-profile.schema.json": (
        "40018e4505d08013a3343ebb5a48178d805e1ffe46eb27e4d49f6d138d46fdf4"
    ),
    "health-probe.schema.json": (
        "29fa30016c31e43e4901b979e7d4ea4e5e3f237412afe2381a08fa264eb3d5b1"
    ),
}
# /readyz reports the running release under package_version (public_probe.py), not
# version; l9-deploy records the deployed version from the probe's version_field.
READYZ_VERSION_FIELD = "package_version"

C1_ADDRESS = "46.62.243.82"
# The host's SSH key since the rebuild of 2026-12-23. With any other key l9-deploy
# refuses to connect.
C1_HOST_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOnH8nkPwtKzBmtyQaw0/KyG3cbi5KF43H1Av/x58ql8"
C1_HOST_KEY_FINGERPRINT = "SHA256:5sS3uc2n+JGw8dTecHLjuxXfx10xGXb3lulw8tntOMo"
L9_MEMORY_VM_ADDRESS = "89.167.34.78"  # a different server; never this profile's target
HOSTNAME = "memory.quantumaipartners.com"
HOST_PORT = 8200
RESERVED_HOST_PORTS = {8100: "Graphiti /graphiti route", 18080: "Cognitive Runtime"}
IMAGE = "ghcr.io/quantum-l9/l9-graphiti-memory"
# ADR-102: the OAuth mode literal and the issuer the server compares with iss,
# character for character (an Auth0 issuer ends with a slash).
OAUTH_AUTH_MODE = "oauth"
OAUTH_ISSUER = "https://quantum-ai-partners.us.auth0.com/"
REQUIRED_ENVIRONMENT = {
    "L9_MEMORY_STORE_BACKEND": "postgres",
    "L9_MEMORY_HTTP_AUTH_REQUIRED": "true",
    "L9_MEMORY_HTTP_AUTH_MODE": OAUTH_AUTH_MODE,
    "L9_MEMORY_HTTP_OAUTH_ISSUER": OAUTH_ISSUER,
    # Compose lets these override runtime.env, so a stale secret-store entry
    # cannot turn on a backend the profile does not declare.
    "L9_MEMORY_PROJECTION_BACKEND": "none",
    "L9_MEMORY_PROJECTION_RUNTIME": "manifest",
    "L9_MEMORY_PROJECTION_MANIFEST": "/etc/l9-memory/projections/facts-v9.yaml",
    "L9_MEMORY_GRAPH_BACKEND": "neo4j",
    "L9_MEMORY_GRAPH_NEO4J_URI": "bolt://l9-graphiti-memory-neo4j:7687",
    "L9_MEMORY_GRAPH_NEO4J_DATABASE": "neo4j",
    "L9_MEMORY_GRAPH_NEO4J_USER": "neo4j",
    "GRAPHITI_MCP_URL": "http://l9-graphiti-memory-mcp:8000",
    "L9_MEMORY_ACTIVE_BACKEND": "none",
}
# ADR-100: neither is a hosted door.
RETIRED_HOSTED_AUTH_MODES = ("signed-agent", "bearer")
# Credentials reach the container only through the Infisical-rendered runtime.env.
SECRET_MARKERS = ("DSN", "KEY", "GRANT", "TOKEN", "PASSWORD", "SECRET", "ASSERTION")
# Operator data (ADR-102, ADR-103): who may use which namespace and which actor
# a person runs through which client. Rendered from the secret store, so the
# operator changes it without a release; never pinned in the profile.
OPERATOR_DATA_SETTINGS = ("L9_MEMORY_OAUTH_GRANTS_JSON", "L9_MEMORY_OAUTH_ACTORS_JSON")
# The Infisical project is named l9-graphite-memory; l9-deploy resolves it by
# exact slug, and no project has the slug l9-graphiti-memory.
SECRETS_PROJECT_SLUG = "l9-graphite-memory-4b-bv"
# The one account l9-deploy's hosts admit over SSH, and never root.
DEPLOY_USER = "l9deploy"

# The data plane: one database container on the runtime network, no host port.
RELEASE_CONTAINER = "l9-graphiti-memory-app-1"  # l9-deploy names it <project.id>-app-1
RUNTIME_NETWORK = "l9-runtime"
DSN_SETTING = "L9_MEMORY_POSTGRES_DSN"
# The one PostgreSQL image any profile command may run: the dump and the restore
# test share it, so a dump is always restored by the major version that wrote it.
POSTGRES_IMAGE = (
    "postgres:16@sha256:9e2cf6287f25c3151f4c9421ccce2b17f3e60061c111a29165e0d2cdd9ff0a97"
)
# As a declared container names it: l9-deploy's image pattern has no tag.
POSTGRES_CONTAINER_IMAGE = POSTGRES_IMAGE.replace(":16@", "@")
POSTGRES_CONTAINER = "l9-graphiti-memory-postgres"
NEO4J_CONTAINER = "l9-graphiti-memory-neo4j"
GRAPHITI_CONTAINER = "l9-graphiti-memory-mcp"
# What the Graphiti server reads from the release's runtime environment, and nothing else of it.
GRAPHITI_KEYS = ["DEEPSEEK_API_KEY", "L9_MEMORY_GRAPH_NEO4J_PASSWORD"]
EMBEDDINGS_CONTAINER = "l9-graphiti-memory-embeddings"
# recovery/memory.toml in l9-deploy loads the old records into this database.
DATABASE = "l9_memory"
NEO4J_PASSWORD_SETTING = "L9_MEMORY_GRAPH_NEO4J_PASSWORD"
BACKUP_DIRECTORY = "/srv/l9/backups/{project}/{environment}"
BACKUP_FILE = "{request_id}.sql.gz"
BACKUP_VERIFY_TOOL = "/usr/local/sbin/l9-backup-verify"
HOST_BACKUP_TOOL = "l9-postgres-backup"  # runs the host's unpinned pg_dump
# What l9-deploy substitutes into every command argument with str.format_map.
COMMAND_FIELDS = {
    "project": "l9-graphiti-memory",
    "environment": "production",
    "request_id": "request-0001",
}
BACKUP_COMMANDS = ("command", "verify_command", "restore_test_command")

# The commands l9-deploy may run inside the release container, and which change data.
OPERATIONS = {
    "maintenance-plan": False,
    "maintenance-apply": True,
    "rebuild-projection-plan": False,
    "rebuild-projection": True,
}
NIGHTLY_OPERATION = "maintenance-plan"
READ_GRANT = "L9_MEMORY_LOCAL_READ_NAMESPACES"
MAINTAIN_GRANT = "L9_MEMORY_LOCAL_MAINTAIN_NAMESPACES"
# A run gets nothing but a name, the read it needs and, where it plans or applies
# maintenance or queues deliveries, MAINTAIN: no write, promote or administrator grant.
OPERATION_SETTINGS = {"L9_MEMORY_LOCAL_PRINCIPAL_ID", READ_GRANT, MAINTAIN_GRANT}
# Namespaces in use: the organization's, a repository's from before ADR-111, Topology's.
NAMESPACES_IN_USE = (
    ORG_NAMESPACE,
    "l9-graphiti-memory",
    "l9.constellation/unscoped",
    "l9.constellation/Quantum-L9/l9-constellation-topology",
)
# A grant setting is a comma-separated list of patterns, so any of these would widen it.
NOT_ONE_NAMESPACE = ("*", "l9.*", "l9?", "[a-z]", "quantum-l9,other", "quantum-l9 other", "", "-x")

_POSTGRES_IMAGE_REFERENCE = re.compile(r"(?<![\w./-])postgres:[^\s'\"]+")
_DSN_LITERAL = re.compile(r"postgres(?:ql)?://|\bpassword\s*=", re.IGNORECASE)
# -p/-P as a docker run or create flag (mkdir -p is not one), or --publish anywhere.
_PUBLISHED_PORT = re.compile(
    r"docker\s+(?:run|create)\b[^;|&]*?\s(?:-p|-P)(?:[\s=]|$)|--publish(?:-all)?\b"
)
_HOST_NETWORK = re.compile(r"--net(?:work)?[\s=]+host\b")
# A value given to a credential on a command line is visible to ps; forwarding
# the variable by name (docker run -e NAME) is not.
_CREDENTIAL_ON_COMMAND_LINE = re.compile(
    r"(?:-e|--env)[\s=]+(?:PG[A-Z]+|DATABASE_URL|POSTGRES_PASSWORD|L9_MEMORY_\w+)=|--dbname"
)
_PRINTS_THE_ENVIRONMENT = re.compile(
    r"\bprintenv\b|\bset\s+-\w*x|\bsh\s+-\w*x|(?:^|[\s;|&])env(?:[\s;|&]|$)"
)


def schema_validator() -> Draft202012Validator:
    documents = {
        name: json.loads((SCHEMAS / name).read_text(encoding="utf-8")) for name in SCHEMA_DIGESTS
    }
    registry: Registry = Registry().with_resources(
        (document["$id"], Resource.from_contents(document)) for document in documents.values()
    )
    return Draft202012Validator(documents["deployment-profile.schema.json"], registry=registry)


def schema_errors(profile: dict[str, Any]) -> list[str]:
    return sorted(error.message for error in schema_validator().iter_errors(profile))


def rendered(command: list[str]) -> list[str]:
    """``command`` as l9-deploy runs it: every argument through ``str.format_map``."""

    return [argument.format_map(COMMAND_FIELDS) for argument in command]


def manifest_embedding() -> dict[str, Any]:
    manifest = ROOT / "config" / "projections" / "facts-v9.yaml"
    embedding: dict[str, Any] = yaml.safe_load(manifest.read_text(encoding="utf-8"))["spec"][
        "embedding"
    ]
    return embedding


def graphiti_configuration() -> dict[str, Any]:
    """The configuration the published Graphiti image carries (tools/graphiti-mcp-server)."""

    path = ROOT / "tools" / "graphiti-mcp-server" / "config.yaml"
    configuration: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return configuration


def _data_plane_violations(profile: dict[str, Any]) -> list[str]:
    """Departures from: PostgreSQL 16 in a container on l9-runtime, no host port."""

    found: list[str] = []

    def require(condition: bool, message: str) -> None:
        if not condition:
            found.append(message)

    def text(command: Any) -> str:
        return " ".join(command) if isinstance(command, list) else ""

    probe_command = profile.get("services", {}).get("postgres", {}).get("probe", {}).get("command")
    backup = profile.get("backup") or {}
    commands: dict[str, Any] = {"postgres probe": probe_command}
    commands.update({f"backup {name}": backup.get(name) for name in BACKUP_COMMANDS})

    for name, command in commands.items():
        script = text(command)
        require(bool(script), f"{name} is required")
        try:
            rendered(command or [])
        except (KeyError, IndexError, ValueError) as error:
            found.append(f"{name} is not valid under str.format_map: {error!r}")
        require(not _DSN_LITERAL.search(script), f"{name} carries a DSN or password literal")
        require(
            not _CREDENTIAL_ON_COMMAND_LINE.search(script),
            f"{name} puts a credential on a command line",
        )
        require(
            not _PRINTS_THE_ENVIRONMENT.search(script),
            f"{name} may print the environment that holds the DSN",
        )
        require(
            not _PUBLISHED_PORT.search(script) and not _HOST_NETWORK.search(script),
            f"{name} publishes a port or joins the host network",
        )
        unpinned = [
            image for image in _POSTGRES_IMAGE_REFERENCE.findall(script) if image != POSTGRES_IMAGE
        ]
        require(
            not unpinned, f"{name} runs a PostgreSQL image other than the pinned one: {unpinned}"
        )

    # The probe: inside the release container, which is on the network and holds the DSN.
    require(
        isinstance(probe_command, list)
        and probe_command[:3] == ["docker", "exec", RELEASE_CONTAINER],
        "the postgres probe must run inside the release container",
    )
    probe = text(probe_command)
    require(DSN_SETTING in probe, "the postgres probe must read the DSN from the environment")
    require("print" not in probe, "the postgres probe must print nothing")

    # The dump: a pinned PostgreSQL 16 pg_dump on the runtime network.
    dump = text(backup.get("command"))
    require(HOST_BACKUP_TOOL not in dump, "the dump must not use the host's unpinned pg_dump tool")
    require(
        f"docker exec {RELEASE_CONTAINER} " in dump and DSN_SETTING in dump,
        "the dump must read the DSN from the running release container",
    )
    require(
        dump.count("pg_dump") == 1 and 0 <= dump.find(POSTGRES_IMAGE) < dump.find("pg_dump"),
        "pg_dump must run once, inside the pinned PostgreSQL 16 image",
    )
    require(
        f"--network {RUNTIME_NETWORK}" in dump,
        f"the dump must run on the {RUNTIME_NETWORK} network, where the database resolves",
    )
    require("pipefail" in dump, "a failed pg_dump must fail the backup command")
    require(
        BACKUP_DIRECTORY in dump and BACKUP_FILE in dump,
        f"the dump must land at {BACKUP_DIRECTORY}/{BACKUP_FILE}",
    )
    require(
        "sha256sum" in dump and ".sha256" in dump,
        "the dump needs its .sha256 beside it for l9-backup-verify",
    )

    verify = text(backup.get("verify_command"))
    require(BACKUP_VERIFY_TOOL in verify, f"verification must use {BACKUP_VERIFY_TOOL}")
    require(BACKUP_DIRECTORY in verify, "verification must read the canonical backup directory")

    # The restore test: a throwaway, network-less container, never the live database.
    restore = text(backup.get("restore_test_command"))
    require("--network none" in restore, "the restore test must be isolated from any network")
    require(
        RUNTIME_NETWORK not in restore
        and RELEASE_CONTAINER not in restore
        and DSN_SETTING not in restore,
        "the restore test must not reach the live database",
    )
    require(POSTGRES_IMAGE in restore, "the restore test must use the pinned PostgreSQL 16 image")
    require(BACKUP_VERIFY_TOOL in restore, "the restore test must verify the dump first")
    require(
        BACKUP_DIRECTORY in restore, "the restore test must read the canonical backup directory"
    )
    require(
        "memory_records" in restore,
        "the restore test must prove the canonical memory_records table",
    )
    return found


def _prerequisite_violations(target: dict[str, Any]) -> list[str]:
    """Departures from: PostgreSQL and Neo4j come up by themselves on an empty host."""

    found: list[str] = []
    prerequisites = target.get("host", {}).get("prerequisites", {})
    containers = {item["name"]: item for item in prerequisites.get("containers", [])}
    volumes = {item["name"] for item in prerequisites.get("volumes", [])}

    def require(condition: bool, message: str) -> None:
        if not condition:
            found.append(message)

    require(
        [item.get("name") for item in prerequisites.get("networks", [])] == [RUNTIME_NETWORK],
        f"the host must provide the {RUNTIME_NETWORK} network",
    )
    require(
        list(containers)
        == [POSTGRES_CONTAINER, NEO4J_CONTAINER, EMBEDDINGS_CONTAINER, GRAPHITI_CONTAINER],
        "the host must run PostgreSQL, Neo4j, the embedding model and Graphiti, in this order",
    )
    for name, data_path in (
        (POSTGRES_CONTAINER, "/var/lib/postgresql/data"),
        (NEO4J_CONTAINER, "/data"),
    ):
        container = containers.get(name, {})
        require(container.get("network") == RUNTIME_NETWORK, f"{name} must join {RUNTIME_NETWORK}")
        durable = [
            mount["source"]
            for mount in container.get("mounts", [])
            if mount["type"] == "volume" and mount["target"] == data_path
        ]
        require(
            len(durable) == 1 and set(durable) <= volumes,
            f"{name} must keep its data in a declared volume",
        )
    postgres = containers.get(POSTGRES_CONTAINER, {})
    require(
        postgres.get("image") == POSTGRES_CONTAINER_IMAGE,
        "the database must run the image its backup and restore test run",
    )
    require(
        postgres.get("bootstrap")
        == {
            "kind": "postgresql-database",
            "role": DATABASE,
            "database": DATABASE,
            "dsn_env": DSN_SETTING,
        },
        f"the database must be created from {DSN_SETTING}",
    )
    require(
        containers.get(NEO4J_CONTAINER, {}).get("bootstrap", {}).get("password_env")
        == NEO4J_PASSWORD_SETTING,
        f"Neo4j must take its password from {NEO4J_PASSWORD_SETTING}",
    )
    graphiti = containers.get(GRAPHITI_CONTAINER, {})
    settings = graphiti.get("bootstrap", {})
    command = " ".join(graphiti.get("command", []))
    require(
        re.fullmatch(re.escape(IMAGE) + "@sha256:(?!0{64})[0-9a-f]{64}", graphiti.get("image", ""))
        is not None,
        "the Graphiti server must run an image this repository published, by digest",
    )
    require(
        graphiti.get("network") == RUNTIME_NETWORK,
        f"{GRAPHITI_CONTAINER} must join {RUNTIME_NETWORK}",
    )
    require(
        settings.get("kind") == "runtime-environment" and settings.get("keys") == GRAPHITI_KEYS,
        f"the Graphiti server must be given exactly {GRAPHITI_KEYS}",
    )
    require(
        f". {settings.get('file')};" in command
        and f"MCP_ALLOWED_HOSTS={GRAPHITI_CONTAINER}:*" in command
        and f"NEO4J_URI=bolt://{NEO4J_CONTAINER}:7687" in command,
        "the Graphiti server must read its keys, admit its own name and use the graph Memory reads",
    )
    embeddings = containers.get(EMBEDDINGS_CONTAINER, {})
    require(
        embeddings.get("network") == RUNTIME_NETWORK and "bootstrap" not in embeddings,
        f"{EMBEDDINGS_CONTAINER} must join {RUNTIME_NETWORK} and is given no key",
    )
    arguments = embeddings.get("command", [])
    served = dict(pairwise(arguments))
    model, _, revision = manifest_embedding()["model"].partition("@")
    require(
        f"/resolve/{revision}/" in served.get("--model-url", "")
        and model in served.get("--model-url", "").lower(),
        "the embedding model must be the one the projection manifest names, at its revision",
    )
    require(
        any(
            mount["type"] == "volume"
            and mount["source"] in volumes
            and served.get("--model", "").startswith(mount["target"] + "/")
            for mount in embeddings.get("mounts", [])
        ),
        "the embedding model's file must be kept in a declared volume",
    )
    embedder = graphiti_configuration()["embedder"]
    require(
        embedder["providers"]["openai"]["api_url"]
        == f"http://{EMBEDDINGS_CONTAINER}:{served.get('--port')}/v1"
        and embedder["dimensions"] == manifest_embedding()["dimensions"],
        "Graphiti's own configuration must ask this container, at the manifest's dimensions",
    )
    return found


def filled(operation: dict[str, Any], values: dict[str, str]) -> tuple[list[str], dict[str, str]]:
    """``operation`` as l9-deploy runs it: its arguments and its settings, values filled in."""

    def text(item: Any) -> str:
        return values[item["parameter"]] if isinstance(item, dict) else str(item)

    settings = operation.get("environment", {})
    return [text(item) for item in operation["command"]], {k: text(v) for k, v in settings.items()}


def _operation_violations(profile: dict[str, Any]) -> list[str]:
    """Departures from: four commands of the package, each bound to one named namespace."""

    found: list[str] = []
    operations: dict[str, Any] = profile.get("operations") or {}

    def require(condition: bool, message: str) -> None:
        if not condition:
            found.append(message)

    require(set(operations) == set(OPERATIONS), f"the operations must be {sorted(OPERATIONS)}")
    for name, operation in operations.items():
        changes_data = OPERATIONS.get(name, True)
        command = operation.get("command", [])
        settings = operation.get("environment", {})
        parameters = operation.get("parameters", {})
        namespace = {"parameter": "namespace"}
        require(command[:1] == ["l9-memory"], f"{name} must run the package's command line")
        require(
            operation.get("changes_data") is changes_data
            and ("--apply" in command) is changes_data,
            f"{name} must say whether it changes data, and only then pass --apply",
        )
        require(
            operation.get("schedule") == ("nightly" if name == NIGHTLY_OPERATION else None),
            f"only {NIGHTLY_OPERATION} runs every night",
        )
        require(
            set(settings) <= OPERATION_SETTINGS,
            f"{name} may hold only {sorted(OPERATION_SETTINGS)}",
        )
        require(
            command[2:4] == ["--group-id", namespace]
            and all(
                settings[key] == namespace
                for key in (READ_GRANT, MAINTAIN_GRANT)
                if key in settings
            ),
            f"{name} must be granted exactly the namespace it runs in",
        )
        pattern = re.compile(parameters.get("namespace", {}).get("pattern", ""))
        require(
            all(pattern.fullmatch(item) for item in NAMESPACES_IN_USE),
            f"{name} must accept every namespace in use",
        )
        require(
            not any(pattern.fullmatch(item) for item in NOT_ONE_NAMESPACE),
            f"{name} must refuse whatever is not one literal namespace",
        )
    nightly = operations.get(NIGHTLY_OPERATION, {}).get("parameters", {})
    require(
        nightly.get("namespace", {}).get("default") == ORG_NAMESPACE,
        f"the nightly run must plan the organization namespace {ORG_NAMESPACE} (ADR-111)",
    )
    apply = operations.get("maintenance-apply", {})
    backup = apply.get("parameters", {}).get("backup", {})
    require(
        "default" not in backup and {"parameter": "backup"} in apply.get("command", []),
        "maintenance-apply must record the backup the caller names (ADR-075)",
    )
    return found


def violations(profile: dict[str, Any]) -> list[str]:
    """Every way ``profile`` departs from the hosted Memory carrier contract."""

    found: list[str] = []

    def require(condition: bool, message: str) -> None:
        if not condition:
            found.append(message)

    project = profile.get("project", {})
    require(project.get("id") == "l9-graphiti-memory", "project id")
    require(project.get("repository") == "Quantum-L9/l9-graphiti-memory", "project repository")
    require(profile.get("artifact", {}).get("image") == IMAGE, "artifact image")

    runtime = profile.get("runtime", {})
    require(runtime.get("architecture") == "linux/amd64", "architecture must be linux/amd64")
    require(runtime.get("container_port") == HOST_PORT, "container port must be 8200")
    require(runtime.get("user") == "non_root", "container must run as non-root")
    require(runtime.get("read_only_root_filesystem") is True, "root filesystem must be read-only")
    environment = runtime.get("environment", {})
    for name, value in REQUIRED_ENVIRONMENT.items():
        require(environment.get(name) == value, f"{name} must be {value}")
    mode = environment.get("L9_MEMORY_HTTP_AUTH_MODE")
    require(
        mode not in RETIRED_HOSTED_AUTH_MODES,
        f"L9_MEMORY_HTTP_AUTH_MODE={mode} is not a hosted door (ADR-100)",
    )
    leaked = [name for name in environment if any(m in name.upper() for m in SECRET_MARKERS)]
    require(not leaked, f"secret-shaped settings in the profile: {leaked}")
    pinned_data = [name for name in OPERATOR_DATA_SETTINGS if name in environment]
    require(
        not pinned_data, f"operator data belongs in runtime.env, not the profile: {pinned_data}"
    )
    require(not runtime.get("volumes"), "no host volume may hold a local ledger")
    require(not profile.get("storage", {}).get("persistent_volumes"), "no persistent volume")

    for phase in ("startup", "post_deploy"):
        probe = profile.get("health", {}).get(phase, {})
        require(
            (probe.get("type"), probe.get("path"), probe.get("expected_status"))
            == ("http", "/readyz", 200),
            f"{phase} health must be GET /readyz -> 200",
        )
        require(
            probe.get("version_field") == READYZ_VERSION_FIELD,
            f"{phase} health must read the deployed version from {READYZ_VERSION_FIELD}",
        )

    postgres = profile.get("services", {}).get("postgres", {})
    require(postgres.get("mode") == "external", "postgres must be an external service")
    require(postgres.get("required") is True, "postgres must be required")
    require(
        postgres.get("probe", {}).get("type") in {"database", "command"},
        "postgres needs a probe that runs on the target",
    )
    found.extend(_data_plane_violations(profile))
    found.extend(_operation_violations(profile))

    secrets = profile.get("secrets", {})
    require(
        (secrets.get("authority"), secrets.get("runtime_mode")) == ("infisical", "deploy_render"),
        "secrets must be Infisical-rendered at deploy",
    )
    require(
        secrets.get("project_slug") == SECRETS_PROJECT_SLUG,
        f"secrets.project_slug must be the Infisical slug {SECRETS_PROJECT_SLUG}",
    )

    targets = profile.get("targets", {})
    require(set(targets) == {"production"}, "exactly one target: production")
    target = targets.get("production", {})
    server = target.get("server", {})
    require(server.get("address") == C1_ADDRESS, f"target must be C1 {C1_ADDRESS}")
    require(server.get("address") != L9_MEMORY_VM_ADDRESS, "target must not be the L9-Memory VM")
    require(server.get("host_key") == C1_HOST_KEY, "the host key must be the rebuilt host's")
    ssh_user = server.get("ssh", {}).get("user")
    require(ssh_user != "root", "the deploy user must not be root")
    require(ssh_user == DEPLOY_USER, f"the deploy user must be {DEPLOY_USER}")
    require(
        target.get("host", {}).get("docker") == "verify", "C1 Docker is verified, never managed"
    )
    require(
        target.get("host", {}).get("backup_tools") == "postgres",
        f"host.backup_tools must stay postgres: it installs {BACKUP_VERIFY_TOOL}",
    )
    found.extend(_prerequisite_violations(target))
    ingress = target.get("ingress", {})
    require(ingress.get("mode") == "caddy", "the host has no web server but the one l9-deploy adds")
    require(ingress.get("hostnames") == [HOSTNAME], f"hostname must be {HOSTNAME}")
    port = ingress.get("host_port")
    require(port == HOST_PORT, "host port must be 8200")
    require(port not in RESERVED_HOST_PORTS, f"host port {port} belongs to another service")
    require(
        target.get("allowed_source_refs") == [f"refs/tags/v{PACKAGE_VERSION}"],
        f"only the release tag v{PACKAGE_VERSION} may deploy",
    )
    return found
