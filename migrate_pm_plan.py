import ast
from pathlib import Path

app_path = Path("app.py")
target = Path("ui/pages/maintenance_plan_helpers.py")

source = app_path.read_text(encoding="utf-8-sig")
tree = ast.parse(source)

names = [
    "_pm_type_table",
    "_pm_grid_view",
    "_pm_template_tab",
    "_pm_import_tab",
    "pick_multi",
    "_due_rows",
    "_pm_due_tab",
    "_pm_follow_tab",
    "_pm_items_tab",
]

nodes = {
    node.name: node
    for node in tree.body
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
}

missing = [name for name in names if name not in nodes]
if missing:
    raise RuntimeError(f"Missing functions: {missing}")

lines = source.splitlines()
functions = []

for name in names:
    node = nodes[name]
    code = "\n".join(lines[node.lineno - 1:node.end_lineno])
    functions.append("\n".join("    " + line if line else "" for line in code.splitlines()))

due_node = next(
    (
        node for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "DUE_COLS" for t in node.targets)
    ),
    None,
)

if due_node is None:
    raise RuntimeError("DUE_COLS definition not found")

due_cols = "\n".join(lines[due_node.lineno - 1:due_node.end_lineno])
due_cols = "\n".join("    " + line if line else "" for line in due_cols.splitlines())

header = '''"""Helper functions for the annual maintenance plan page."""

def create_maintenance_plan_helpers(
    *,
    st, pd, db, report, date, ROLE, PROD, MAINT,
    cdb, render_kpi_cards, show_df, _h, ltr, seg, done,
    add_priority_column, filter_bar, _show_blank, record_browser,
):
    """Build annual maintenance plan page callbacks."""

'''

footer = '''
    return {
        "grid_view": _pm_grid_view,
        "items_tab": _pm_items_tab,
        "follow_tab": _pm_follow_tab,
        "template_tab": _pm_template_tab,
        "import_tab": _pm_import_tab,
        "due_tab": _pm_due_tab,
    }
'''

target.write_text(
    header + due_cols + "\n\n" + "\n\n".join(functions) + "\n" + footer,
    encoding="utf-8",
)

print(f"Created {target} with {len(names)} functions.")
