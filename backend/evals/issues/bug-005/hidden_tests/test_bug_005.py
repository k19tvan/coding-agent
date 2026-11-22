"""Hidden acceptance tests for bug-005: transaction starters in StatementSplitter."""

import pytest
import sqlparse


@pytest.mark.parametrize(
    "tx_starter",
    [
        "BEGIN WORK;",
        "BEGIN DEFERRED;",
        "BEGIN IMMEDIATE;",
        "BEGIN EXCLUSIVE;",
        "BEGIN DEFERRED TRANSACTION;",
    ],
)
def test_split_transaction_variants(tx_starter):
    sql = f"{tx_starter} INSERT INTO items VALUES (1); COMMIT;"
    stmts = sqlparse.split(sql)
    assert stmts == [tx_starter, "INSERT INTO items VALUES (1);", "COMMIT;"]
