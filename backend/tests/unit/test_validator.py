import pytest
from app.tools.sql_validator import SQLValidator

def test_validator_safe_query():
    validator = SQLValidator(dialect="postgres")
    sql = "SELECT id, name FROM users LIMIT 10;"
    valid_schema = {"users": ["id", "name"]}
    
    result = validator.validate(sql, valid_schema)
    
    assert result["valid"] is True
    assert result["status"] == "SAFE"
    assert "users" in result["tables_used"]

def test_validator_blocks_drop():
    validator = SQLValidator(dialect="postgres")
    sql = "DROP TABLE users;"
    
    result = validator.validate(sql)
    
    assert result["valid"] is False
    assert result["status"] == "UNSAFE"
    assert any("Disallowed query type" in e for e in result["errors"])

def test_validator_detects_multiple_statements():
    validator = SQLValidator(dialect="postgres")
    sql = "SELECT * FROM users; DELETE FROM users;"
    
    result = validator.validate(sql)
    
    assert result["valid"] is False
    assert result["status"] == "UNSAFE"
    assert any("Multiple statements" in e for e in result["errors"])

def test_validator_detects_hallucinated_table():
    validator = SQLValidator(dialect="postgres")
    sql = "SELECT * FROM fake_table;"
    valid_schema = {"users": ["id", "name"]}
    
    result = validator.validate(sql, valid_schema)
    
    assert result["valid"] is False
    assert result["status"] == "UNSAFE"
    assert any("does not exist" in e for e in result["errors"])


def test_validator_blocks_dangerous_functions_and_into():
    validator = SQLValidator(dialect="postgres")
    res_sleep = validator.validate("SELECT pg_sleep(10);")
    assert res_sleep["valid"] is False
    assert any("Disallowed SQL function" in e for e in res_sleep["errors"])

    res_into = validator.validate("SELECT * INTO new_tbl FROM users;")
    assert res_into["valid"] is False

    res_trunc = validator.validate("TRUNCATE TABLE users;")
    assert res_trunc["valid"] is False

