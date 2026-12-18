from db import fetch_all


def get_group_balances(group_id):
    # Get all members in the group
    members = fetch_all(
        """
        SELECT m.member_id, m.member_name
        FROM group_members gm
        JOIN members m ON gm.member_id = m.member_id
        WHERE gm.group_id = %s
        """,
        (group_id,)
    )

    balances = {}
    for m in members:
        balances[m["member_id"]] = {
            "member_id": m["member_id"],
            "member_name": m["member_name"],
            "net_balance": 0.0
        }

    # Add total amount paid by each member
    paid_rows = fetch_all(
        """
        SELECT paid_by AS member_id, SUM(amount) AS total_paid
        FROM expenses
        WHERE group_id = %s
        GROUP BY paid_by
        """,
        (group_id,)
    )
    for row in paid_rows:
        m_id = row["member_id"]
        if m_id in balances:
            balances[m_id]["net_balance"] += float(row["total_paid"])

    # Subtract total share owed by each member
    share_rows = fetch_all(
        """
        SELECT es.member_id, SUM(es.share_amount) AS total_share
        FROM expense_splits es
        JOIN expenses e ON es.expense_id = e.expense_id
        WHERE e.group_id = %s
        GROUP BY es.member_id
        """,
        (group_id,)
    )
    for row in share_rows:
        m_id = row["member_id"]
        if m_id in balances:
            balances[m_id]["net_balance"] -= float(row["total_share"])

    # Apply settlements (payer gets +credit, receiver gets -credit)
    settlement_rows = fetch_all(
        """
        SELECT paid_by, paid_to, amount
        FROM settlements
        WHERE group_id = %s
        """,
        (group_id,)
    )
    for row in settlement_rows:
        payer = row["paid_by"]
        receiver = row["paid_to"]
        amt = float(row["amount"])
        if payer in balances:
            balances[payer]["net_balance"] += amt
        if receiver in balances:
            balances[receiver]["net_balance"] -= amt

    # Round final balances to 2 decimal places
    result = []
    for info in balances.values():
        info["net_balance"] = round(info["net_balance"], 2)
        result.append(info)

    return result


def simplify_debts(group_id):
    balances = get_group_balances(group_id)

    creditors = []
    debtors = []

    for b in balances:
        if b["net_balance"] > 0:
            creditors.append([b["member_id"], b["member_name"], b["net_balance"]])
        elif b["net_balance"] < 0:
            debtors.append([b["member_id"], b["member_name"], -b["net_balance"]])

    # Sort largest amounts first
    creditors.sort(key=lambda x: x[2], reverse=True)
    debtors.sort(key=lambda x: x[2], reverse=True)

    transactions = []
    i = 0
    j = 0

    while i < len(debtors) and j < len(creditors):
        debtor_id, debtor_name, debt_amt = debtors[i]
        creditor_id, creditor_name, credit_amt = creditors[j]

        settle_amt = round(min(debt_amt, credit_amt), 2)

        if settle_amt > 0:
            transactions.append({
                "from_id": debtor_id,
                "from_name": debtor_name,
                "to_id": creditor_id,
                "to_name": creditor_name,
                "amount": settle_amt
            })

        debtors[i][2] = round(debt_amt - settle_amt, 2)
        creditors[j][2] = round(credit_amt - settle_amt, 2)

        if debtors[i][2] == 0:
            i += 1
        if creditors[j][2] == 0:
            j += 1

    return transactions