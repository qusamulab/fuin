import pytest

from fuin.axml.info import parse_manifest
from tests.fixtures import make_axml


@pytest.mark.parametrize("debuggable", [True, False, None])
def test_debuggable_attribute_and_android_default(debuggable):
    info = parse_manifest(make_axml(debuggable=debuggable))
    assert info["debuggable"] is bool(debuggable)
    assert parse_manifest(b"invalid")["debuggable"] is None
