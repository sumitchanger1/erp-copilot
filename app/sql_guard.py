"""Guarded text-to-SQL.

The LLM may write SQL, but we never trust it. Every query is parsed (sqlglot) and:
  1. must be exactly ONE read-only SELECT statement,
  2. may only touch an allow-list of business tables (no users/tenants/documents),
  3. has every table reference REWRITTEN into a tenant-filtered subquery:
         sales_orders s   ->   (SELECT * FROM sales_orders WHERE tenant_id = 7) AS s
     so even `WHERE tenant_id = 99` or a UNION cannot reach another tenant's rows.
"""
import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

ALLOWED_TABLES = {"customers", "vendors", "products", "sales_orders", "purchase_orders", "inventory"}
BLOCKED_FUNCTIONS = {"sleep", "benchmark", "load_file", "pg_sleep", "sys_exec", "sys_eval"}
_FORBIDDEN_NAMES = ["Insert", "Update", "Delete", "Drop", "Create", "Alter", "AlterTable",
                    "Command", "Into", "Set", "Use", "Merge", "TruncateTable", "Grant"]
FORBIDDEN_NODES = tuple(getattr(exp, n) for n in _FORBIDDEN_NAMES if hasattr(exp, n))


class GuardError(ValueError):
    """Raised when LLM-written SQL is rejected."""


def secure_query(sql: str, tenant_id: int, dialect: str = "mysql") -> str:
    try:
        statements = [s for s in sqlglot.parse(sql, read=dialect) if s is not None]
    except SqlglotError as e:
        raise GuardError(f"Could not parse SQL: {e}") from e

    if len(statements) != 1:
        raise GuardError("Exactly one SQL statement is allowed.")
    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.Union)):
        raise GuardError("Only SELECT queries are allowed.")

    for node in tree.walk():
        if isinstance(node, FORBIDDEN_NODES):
            raise GuardError(f"Forbidden SQL construct: {type(node).__name__}")
        if isinstance(node, (exp.Anonymous, exp.Func)):
            fname = (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).lower()
            if fname in BLOCKED_FUNCTIONS:
                raise GuardError(f"Function not allowed: {fname}")

    cte_names = {cte.alias.lower() for cte in tree.find_all(exp.CTE)}
    for table in list(tree.find_all(exp.Table)):
        name = table.name.lower()
        if name in cte_names and not table.db:
            continue
        if table.db or table.catalog:
            raise GuardError("Schema-qualified table names are not allowed.")
        if name not in ALLOWED_TABLES:
            raise GuardError(f"Table not allowed: {name}")
        inner = sqlglot.select("*").from_(name).where(f"tenant_id = {int(tenant_id)}")
        alias = table.args.get("alias") or exp.TableAlias(this=exp.to_identifier(name))
        table.replace(exp.Subquery(this=inner, alias=alias))

    return tree.sql(dialect=dialect)
