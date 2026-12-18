from db import get_connection, fetch_all, fetch_one


VALID_CATEGORIES = ["Food", "Travel", "Stay", "Shopping", "Other"]


def is_group_member(group_id, member_id):
    row = fetch_one(
        "SELECT 1 FROM group_members WHERE group_id = %s AND member_id = %s",
        (group_id, member_id)
    )
    return row is not None


def add_expense(group_id, paid_by, title, category, amount, split_type, expense_date, splits_data):
    title = title.strip()
    amount = round(float(amount), 2)

    if title == "":
        raise ValueError("Expense title cannot be empty.")
    if amount <= 0:
        raise ValueError("Amount must be greater than zero.")
    if category not in VALID_CATEGORIES:
        raise ValueError("Invalid category.")
    if not is_group_member(group_id, paid_by):
        raise ValueError("Payer must be a member of this group.")
    if not splits_data:
        raise ValueError("At least one participant is required.")

    # Check all participants belong to the group
    for member_id in splits_data:
        if not is_group_member(group_id, member_id):
            raise ValueError(f"Member ID {member_id} is not in this group.")

    # Calculate shares based on split_type
    final_shares = {}

    if split_type == "equal":
        members_list = list(splits_data.keys())
        count = len(members_list)
        base_share = round(amount / count, 2)

        for m_id in members_list:
            final_shares[m_id] = base_share

        # Adjust any rounding difference (e.g., 0.01) to the first member
        diff = round(amount - sum(final_shares.values()), 2)
        first_member = members_list[0]
        final_shares[first_member] = round(final_shares[first_member] + diff, 2)

    elif split_type == "exact":
        total_given = round(sum(splits_data.values()), 2)
        if total_given != amount:
            raise ValueError(f"Exact shares ({total_given}) must equal total amount ({amount}).")
        for m_id, share in splits_data.items():
            if share < 0:
                raise ValueError("Share amount cannot be negative.")
            final_shares[m_id] = round(float(share), 2)

    elif split_type == "percent":
        total_percent = round(sum(splits_data.values()), 2)
        if total_percent != 100.0:
            raise ValueError(f"Percentages ({total_percent}%) must add up to 100%.")
        members_list = list(splits_data.keys())
        for m_id, pct in splits_data.items():
            if pct < 0:
                raise ValueError("Percentage cannot be negative.")
            final_shares[m_id] = round((amount * pct) / 100, 2)

        # Adjust any rounding difference to the first member
        diff = round(amount - sum(final_shares.values()), 2)
        first_member = members_list[0]
        final_shares[first_member] = round(final_shares[first_member] + diff, 2)

    else:
        raise ValueError("Invalid split type. Use 'equal', 'exact', or 'percent'.")

    # Save expense and splits together in one transaction
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO expenses (group_id, paid_by, title, category, amount, split_type, expense_date)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (group_id, paid_by, title, category, amount, split_type, expense_date)
        )
        expense_id = cursor.lastrowid

        for m_id, share_amt in final_shares.items():
            cursor.execute(
                """
                INSERT INTO expense_splits (expense_id, member_id, share_amount)
                VALUES (%s, %s, %s)
                """,
                (expense_id, m_id, share_amt)
            )

        conn.commit()
        return expense_id
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


def get_group_expenses(group_id):
    query = """
        SELECT e.expense_id, e.title, e.category, e.amount, e.split_type, e.expense_date, m.member_name AS paid_by_name
        FROM expenses e
        JOIN members m ON e.paid_by = m.member_id
        WHERE e.group_id = %s
        ORDER BY e.expense_date DESC, e.expense_id DESC
    """
    return fetch_all(query, (group_id,))