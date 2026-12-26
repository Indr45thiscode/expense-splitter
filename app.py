from datetime import date
from flask import Flask, render_template, request, redirect, url_for, flash
from db import fetch_all, fetch_one
import groups
import expenses
import balances
import settlements

app = Flask(__name__)
app.secret_key = "hisaab_simple_secret"


def get_reports(group_id):
    # 1. Total spending of a group
    total_row = fetch_one(
        "SELECT COALESCE(SUM(amount), 0) AS total_spent FROM expenses WHERE group_id = %s",
        (group_id,)
    )
    total_spent = float(total_row["total_spent"]) if total_row else 0.0

    # 2. Spending by category
    by_category = fetch_all(
        """
        SELECT category, SUM(amount) AS total
        FROM expenses
        WHERE group_id = %s
        GROUP BY category
        ORDER BY total DESC
        """,
        (group_id,)
    )

    # 3. Each member: paid, share, difference (without settlements)
    member_summary = fetch_all(
        """
        SELECT
            m.member_id,
            m.member_name,
            COALESCE(p.total_paid, 0) AS paid,
            COALESCE(s.total_share, 0) AS share,
            COALESCE(p.total_paid, 0) - COALESCE(s.total_share, 0) AS difference
        FROM group_members gm
        JOIN members m ON gm.member_id = m.member_id
        LEFT JOIN (
            SELECT paid_by AS member_id, SUM(amount) AS total_paid
            FROM expenses
            WHERE group_id = %s
            GROUP BY paid_by
        ) p ON p.member_id = m.member_id
        LEFT JOIN (
            SELECT es.member_id, SUM(es.share_amount) AS total_share
            FROM expense_splits es
            JOIN expenses e ON es.expense_id = e.expense_id
            WHERE e.group_id = %s
            GROUP BY es.member_id
        ) s ON s.member_id = m.member_id
        WHERE gm.group_id = %s
        ORDER BY m.member_name
        """,
        (group_id, group_id, group_id)
    )

    # 4. Three biggest expenses
    top_expenses = fetch_all(
        """
        SELECT e.title, e.category, e.amount, e.expense_date, m.member_name AS paid_by_name
        FROM expenses e
        JOIN members m ON e.paid_by = m.member_id
        WHERE e.group_id = %s
        ORDER BY e.amount DESC
        LIMIT 3
        """,
        (group_id,)
    )

    # 5. Spending by day
    by_day = fetch_all(
        """
        SELECT expense_date, SUM(amount) AS total
        FROM expenses
        WHERE group_id = %s
        GROUP BY expense_date
        ORDER BY expense_date DESC
        """,
        (group_id,)
    )

    return {
        "total_spent": total_spent,
        "by_category": by_category,
        "member_summary": member_summary,
        "top_expenses": top_expenses,
        "by_day": by_day,
    }


@app.route("/")
def home():
    all_groups = groups.get_all_groups()
    all_members = fetch_all("SELECT member_id, member_name, phone FROM members ORDER BY member_name")
    selected_group_id = request.args.get("group_id", type=int)

    if not selected_group_id and all_groups:
        selected_group_id = all_groups[0]["group_id"]

    members = []
    available_members = []
    expense_list = []
    balance_list = []
    debt_list = []
    settlement_list = []
    reports = None

    if selected_group_id:
        members = groups.get_group_members(selected_group_id)
        group_member_ids = {m["member_id"] for m in members}
        available_members = [m for m in all_members if m["member_id"] not in group_member_ids]

        expense_list = expenses.get_group_expenses(selected_group_id)
        balance_list = balances.get_group_balances(selected_group_id)
        debt_list = balances.simplify_debts(selected_group_id)
        settlement_list = settlements.get_group_settlements(selected_group_id)
        reports = get_reports(selected_group_id)

    return render_template(
        "index.html",
        all_groups=all_groups,
        all_members=all_members,
        selected_group_id=selected_group_id,
        members=members,
        available_members=available_members,
        expense_list=expense_list,
        balance_list=balance_list,
        debt_list=debt_list,
        settlement_list=settlement_list,
        reports=reports,
        categories=expenses.VALID_CATEGORIES,
        today=str(date.today())
    )


@app.route("/add_member", methods=["POST"])
def add_member():
    group_id = request.form.get("group_id", type=int)
    try:
        name = request.form["name"].strip()
        phone = request.form["phone"].strip()
        m_id = groups.add_member(name, phone)
        flash(f"Added {name} (ID: {m_id}) successfully!", "success")
    except Exception as err:
        flash(f"Error: {err}", "error")
    if group_id:
        return redirect(url_for("home", group_id=group_id))
    return redirect(url_for("home"))


@app.route("/create_group", methods=["POST"])
def create_group():
    try:
        group_name = request.form["group_name"].strip()
        g_id = groups.create_group(group_name)
        flash(f"Group '{group_name}' created!", "success")
        return redirect(url_for("home", group_id=g_id))
    except Exception as err:
        flash(f"Error: {err}", "error")
        return redirect(url_for("home"))


@app.route("/add_member_to_group", methods=["POST"])
def add_member_to_group():
    group_id = int(request.form["group_id"])
    try:
        member_id = int(request.form["member_id"])
        groups.add_member_to_group(group_id, member_id)
        flash("Member added to the group!", "success")
    except Exception as err:
        flash(f"Error: {err}", "error")
    return redirect(url_for("home", group_id=group_id))


@app.route("/add_expense", methods=["POST"])
def add_expense():
    group_id = int(request.form["group_id"])
    try:
        paid_by = int(request.form["paid_by"])
        title = request.form["title"].strip()
        category = request.form["category"]
        amount = float(request.form["amount"])
        split_type = request.form["split_type"]
        expense_date = request.form["expense_date"] or str(date.today())

        selected_ids = [int(x) for x in request.form.getlist("selected_members")]
        if not selected_ids:
            raise ValueError("Please select at least one member who shared this expense.")

        splits_data = {}
        if split_type == "equal":
            for m_id in selected_ids:
                splits_data[m_id] = 1
        else:
            for m_id in selected_ids:
                raw_val = request.form.get(f"split_val_{m_id}", "").strip()
                if raw_val == "":
                    raise ValueError("Please enter split value for every selected member.")
                splits_data[m_id] = float(raw_val)

        expenses.add_expense(
            group_id, paid_by, title, category, amount, split_type, expense_date, splits_data
        )
        flash(f"Expense '{title}' saved!", "success")
    except Exception as err:
        flash(f"Error: {err}", "error")
    return redirect(url_for("home", group_id=group_id))


@app.route("/record_settlement", methods=["POST"])
def record_settlement():
    group_id = int(request.form["group_id"])
    try:
        paid_by = int(request.form["paid_by"])
        paid_to = int(request.form["paid_to"])
        amount = float(request.form["amount"])
        settled_on = request.form["settled_on"] or str(date.today())
        settlements.record_settlement(group_id, paid_by, paid_to, amount, settled_on)
        flash(f"Settlement of Rs. {amount:.2f} recorded!", "success")
    except Exception as err:
        flash(f"Error: {err}", "error")
    return redirect(url_for("home", group_id=group_id))


if __name__ == "__main__":
    app.run(debug=True)