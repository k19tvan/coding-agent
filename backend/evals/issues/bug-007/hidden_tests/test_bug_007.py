"""Hidden acceptance tests for bug-007: compact CASE formatting in formatter and ReindentFilter."""

import sqlparse
from sqlparse.filters.reindent import ReindentFilter


def test_format_reindent_compact_case_single_line():
    sql = "case when foo then 1 else bar end"
    assert sqlparse.format(sql, reindent=True, compact=True) == "case when foo then 1 else bar end"
    assert sqlparse.format(sql, reindent=True, compact=False) == "case\n    when foo then 1\n    else bar\nend"


def test_reindent_filter_direct_compact_case_no_end_newline():
    stmt = sqlparse.parse("CASE WHEN a = 1 THEN 'yes' ELSE 'no' END")[0]
    flt = ReindentFilter(compact=True)
    flt.process(stmt)
    assert "\n" not in str(stmt)
