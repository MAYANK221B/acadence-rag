"""Test connection setup without depending on a live database."""

from unittest.mock import Mock

import pytest

from acadence_rag import db


def test_connect_registers_vector_adapter(monkeypatch):
    dsn = "postgresql://localhost:5432/acadence_test"
    monkeypatch.setenv("ACADENCE_DATABASE_URL", dsn)
    driver = Mock()
    register = Mock()
    monkeypatch.setattr(db.psycopg, "connect", driver)
    monkeypatch.setattr(db, "register_vector", register)

    assert db.connect() is driver.return_value
    driver.assert_called_once_with(dsn)
    register.assert_called_once_with(driver.return_value)


def test_connect_requires_configuration(monkeypatch):
    monkeypatch.delenv("ACADENCE_DATABASE_URL", raising=False)
    driver = Mock()
    monkeypatch.setattr(db.psycopg, "connect", driver)

    with pytest.raises(RuntimeError, match="ACADENCE_DATABASE_URL"):
        db.connect()
    driver.assert_not_called()


def test_connect_closes_on_vector_registration_failure(monkeypatch):
    monkeypatch.setenv("ACADENCE_DATABASE_URL", "postgresql://localhost/acadence_test")
    driver = Mock()
    monkeypatch.setattr(db.psycopg, "connect", driver)
    monkeypatch.setattr(
        db, "register_vector", Mock(side_effect=ValueError("no vector"))
    )

    with pytest.raises(ValueError, match="no vector"):
        db.connect()
    driver.return_value.close.assert_called_once_with()
