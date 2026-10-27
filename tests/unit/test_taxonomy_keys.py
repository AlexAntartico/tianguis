"""Pruebas unitarias del validador de claves de taxonomía (sin DB ni red)."""

from __future__ import annotations

import pytest

from tianguis.domain.taxonomy import (
    ALPHABET,
    CATEGORY_CODE_LEN,
    ERROR_INVALID_CAT,
    ERROR_INVALID_SUBCAT,
    SEGMENT_LEN,
    SUBCAT_CODE_LEN,
    InvalidTaxonomyKey,
    is_valid_category,
    is_valid_segment,
    is_valid_subcat,
    split_subcat,
    validate_category,
    validate_subcat,
)

pytestmark = pytest.mark.unit


def test_alphabet__has_exactly_32_symbols_without_confusing_characters() -> None:
    assert ALPHABET == "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    assert len(ALPHABET) == 32
    assert set(ALPHABET).isdisjoint(set("OI01"))
    assert set(ALPHABET) >= set("0123456789") - set("01")
    assert len(set(ALPHABET)) == len(ALPHABET)


def test_constants__document_the_key_format() -> None:
    assert (SEGMENT_LEN, CATEGORY_CODE_LEN) == (3, 3)
    assert SUBCAT_CODE_LEN == 7


@pytest.mark.parametrize("segment", ["CMP", "LAP", "A2Z", "999", "ZZZ", "2AB"])
def test_is_valid_segment__accepts_three_symbols_from_the_alphabet(segment: str) -> None:
    assert is_valid_segment(segment) is True


@pytest.mark.parametrize(
    "segment",
    [
        "",
        "CM",
        "CMPX",
        "CMO",  # O prohibida
        "CMI",  # I prohibida
        "CM0",  # 0 prohibido
        "CM1",  # 1 prohibido
        "cmP",  # no se normaliza
        "CM ",
        "C MP",
        "C-M",
        "C:M",
        "ÁAA",
        "CMé",
    ],
)
def test_is_valid_segment__rejects_forbidden_characters_or_length(segment: str) -> None:
    assert is_valid_segment(segment) is False


@pytest.mark.parametrize("code", ["CMP", "A2Z", "999"])
def test_is_valid_category__accepts_single_segment(code: str) -> None:
    assert is_valid_category(code) is True


@pytest.mark.parametrize("code", ["", "CMP:LAP", "CM", "CMO", "cmp", "CMPX"])
def test_is_valid_category__rejects_other_shapes(code: str) -> None:
    assert is_valid_category(code) is False


@pytest.mark.parametrize("code", ["CMP:LAP", "A2Z:999", "ZZZ:ZZZ", "234:567"])
def test_is_valid_subcat__accepts_two_valid_segments(code: str) -> None:
    assert is_valid_subcat(code) is True


@pytest.mark.parametrize(
    "code",
    [
        "",
        "CMPLAP",  # sin separador
        "CMP:",  # subcategoría vacía
        ":LAP",  # categoría vacía
        "CMP:LAP:EXTRA",  # separador de más
        "CMP::LAP",
        "CMP:LAPX",  # longitud del segundo nivel
        "CM:LAP",  # longitud del primer nivel
        "CMP: LAP",
        "CMP:LAP ",
        " cmp:lap",
        "cmp:lap",
        "CMP:OAP",  # O prohibida
        "CMP:LIP",  # I prohibida
        "CMP:L0P",  # 0 prohibido
        "CMP:L1P",  # 1 prohibido
    ],
)
def test_is_valid_subcat__rejects_invalid_keys(code: str) -> None:
    assert is_valid_subcat(code) is False


@pytest.mark.parametrize("code", ["CMP", "A2Z", "999"])
def test_validate_category__returns_the_valid_code(code: str) -> None:
    assert validate_category(code) == code


@pytest.mark.parametrize("code", ["CM", "CMPX", "CMO", "cmp", "", "CMP:LAP"])
def test_validate_category__raises_invalid_cat_code(code: str) -> None:
    with pytest.raises(InvalidTaxonomyKey) as exc_info:
        validate_category(code)

    assert exc_info.value.code == ERROR_INVALID_CAT
    assert isinstance(exc_info.value, ValueError)


@pytest.mark.parametrize("code", ["CMP:LAP", "A2Z:999"])
def test_validate_subcat__returns_the_valid_code(code: str) -> None:
    assert validate_subcat(code) == code


@pytest.mark.parametrize("code", ["CMP", "CMP:", "CMP:OAP", "cmp:lap", "CMPLAP"])
def test_validate_subcat__raises_invalid_subcat_code(code: str) -> None:
    with pytest.raises(InvalidTaxonomyKey) as exc_info:
        validate_subcat(code)

    assert exc_info.value.code == ERROR_INVALID_SUBCAT
    assert isinstance(exc_info.value, ValueError)


def test_validate_subcat__message_includes_the_offending_code() -> None:
    with pytest.raises(InvalidTaxonomyKey) as exc_info:
        validate_subcat("CMP:OAP")

    assert "CMP:OAP" in str(exc_info.value)


def test_validate_subcat__does_not_normalize_case() -> None:
    with pytest.raises(InvalidTaxonomyKey):
        validate_subcat("cmp:lap")


@pytest.mark.parametrize(
    ("code", "expected"),
    [("CMP:LAP", ("CMP", "LAP")), ("A2Z:999", ("A2Z", "999"))],
)
def test_split_subcat__splits_valid_keys(code: str, expected: tuple[str, str]) -> None:
    assert split_subcat(code) == expected


@pytest.mark.parametrize("code", ["CMP", "CMP:LAP:EXTRA", "CMP:"])
def test_split_subcat__raises_for_invalid_keys(code: str) -> None:
    with pytest.raises(InvalidTaxonomyKey) as exc_info:
        split_subcat(code)

    assert exc_info.value.code == ERROR_INVALID_SUBCAT
