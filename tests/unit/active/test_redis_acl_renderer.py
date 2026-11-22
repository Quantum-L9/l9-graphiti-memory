# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/unit/active/test_redis_acl_renderer.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

import importlib.util
from pathlib import Path

import pytest

TOOL = Path(__file__).parents[3] / "tools/assurance/render_active_memory_redis_acl.py"
spec = importlib.util.spec_from_file_location("acl_renderer", TOOL)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def arguments(**kw):
    class A:
        pass

    a = A()
    a.username = "active-memory"
    a.key_prefix = "l9gm:active"
    a.channel_prefix = None
    a.deployment_hash = "0" * 16
    a.password_hash = "a" * 64
    a.allow_nopass_development = False
    a.format = "acl-file"
    for k, v in kw.items():
        setattr(a, k, v)
    return a


def manifest():
    return mod.load(
        Path(__file__).parents[3]
        / "src/l9_graphite_memory/resources/active_memory_redis_capabilities.yaml"
    )


def test_secure_acl_is_reset_first_and_restricted():
    out = mod.render(arguments(), manifest())
    assert " reset on #" in out
    assert " resetkeys " in out
    assert " resetchannels " in out
    assert " -@all " in out
    assert "+@" not in out
    assert " nopass " not in out


def test_nopass_rejected_without_explicit_dev_flag():
    args = arguments(password_hash=None)
    acl_manifest = manifest()
    with pytest.raises(ValueError):
        mod.render(args, acl_manifest)


def test_explicit_development_nopass():
    assert " nopass " in mod.render(
        arguments(password_hash=None, allow_nopass_development=True), manifest()
    )


def test_psubscribe_not_granted():
    assert "+psubscribe" not in mod.render(arguments(), manifest())


def test_injective_instance_keys_stay_inside_the_rendered_acl():
    """ADP-03: the length-prefixed instance keys match the rendered key patterns."""

    import fnmatch

    from l9_graphite_memory.active.deployment import (
        ActiveDeployment,
        DeploymentEnvironment,
        derive_deployment_hash,
    )
    from l9_graphite_memory.active.redis_adapters import RedisActiveStore

    deployment = ActiveDeployment(
        deployment_id="acl-test",
        trust_domain="acl",
        environment=DeploymentEnvironment.TEST,
    )
    store = RedisActiveStore("redis://unused", deployment, client=object())
    out = mod.render(arguments(deployment_hash=derive_deployment_hash(deployment)), manifest())
    patterns = [token[1:] for token in out.split() if token.startswith("~")]
    keys = [
        store._presence_key("a:b", "c"),
        store._context_key("a", "b:c"),
        store._lease_key("agent.x-1", "instance:9"),
        store._index_key(),
    ]
    assert len(set(keys[:2])) == 2
    for key in keys:
        assert any(fnmatch.fnmatchcase(key, p) for p in patterns), key
    assert store._presence_key("a:b", "c") != store._presence_key("a", "b:c")
