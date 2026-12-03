import pytest

from config import _parse_admin_ids


def test_parse_admin_ids():
    assert _parse_admin_ids("1, 2,,3") == {1, 2, 3}
    assert _parse_admin_ids("") == set()


def test_parse_admin_ids_rejects_garbage():
    with pytest.raises(ValueError, match="ADMIN_IDS"):
        _parse_admin_ids("123, abc")
