"""Packaging check: tests can import the src/vibrations package."""


def test_import_vibrations():
    import vibrations

    assert vibrations.__file__.endswith("src/vibrations/__init__.py")
