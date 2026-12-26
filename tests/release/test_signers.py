from subprocess import CompletedProcess

import pytest

from fuin.release import signers


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Android Debug", "error"),
        ("Fuin Debug", "error"),
        ("Example Release", "pass"),
    ],
)
def test_signature_detection(monkeypatch, name, expected):
    monkeypatch.setattr(signers, "find_build_tool", lambda _: "apksigner")

    def verify(argv, **kwargs):
        assert argv[1:3] == ["verify", "--print-certs"]
        return CompletedProcess(argv, 0, f"Signer #1 certificate DN: O=Example, CN={name}, C=US\n")

    monkeypatch.setattr(signers, "run_tool", verify)
    assert signers.check_signature("app.apk")[0] == expected


@pytest.mark.parametrize(
    ("digests", "status"),
    [(["aa"], "pass"), (["bb"], "error"), (["aa", "bb"], "error"), ([], "error")],
)
def test_check_signer_pin_requires_one_expected_certificate(monkeypatch, digests, status):
    monkeypatch.setattr(signers, "find_build_tool", lambda _: "apksigner")
    lines = "".join(
        f"Signer #{i} certificate DN: CN=Sample\nSigner #{i} certificate SHA-256 digest: {s * 32}\n"
        for i, s in enumerate(digests, 1)
    )
    monkeypatch.setattr(signers, "run_tool", lambda cmd, **kw: CompletedProcess(cmd, 0, lines))
    assert signers.check_signature("demo.apk", ":".join(["AA"] * 32))[0] == status
    with pytest.raises(ValueError, match="64 hex"):
        signers.normalize_cert("123")
