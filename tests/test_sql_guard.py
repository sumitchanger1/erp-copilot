import pytest

from app.sql_guard import GuardError, secure_query


@pytest.mark.parametrize("sql", [
    "DELETE FROM sales_orders",
    "DROP TABLE customers",
    "UPDATE products SET price = 0",
    "INSERT INTO customers (name) VALUES ('x')",
    "SELECT 1; DROP TABLE customers",
    "SELECT * FROM users",                       # password hashes
    "SELECT * FROM tenants",
    "SELECT * FROM documents",
    "SELECT * FROM information_schema.tables",   # schema-qualified
    "SELECT SLEEP(10)",
    "SHOW TABLES",
    "SELECT * FROM customers INTO OUTFILE '/tmp/x'",
])
def test_rejects_dangerous_sql(sql):
    with pytest.raises(GuardError):
        secure_query(sql, tenant_id=1, dialect="mysql")


def test_every_table_is_wrapped_in_tenant_filter():
    out = secure_query("SELECT c.name, SUM(s.amount) FROM customers c JOIN sales_orders s "
                       "ON s.customer_id = c.id GROUP BY c.name", tenant_id=5, dialect="mysql")
    assert out.count("tenant_id = 5") == 2


def test_cte_and_union_are_allowed_and_scoped():
    out = secure_query("WITH t AS (SELECT * FROM products) SELECT name FROM t UNION SELECT name FROM vendors",
                       tenant_id=3, dialect="mysql")
    assert out.count("tenant_id = 3") == 2
