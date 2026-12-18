from db import fetch_all, execute
from expenses import is_group_member


def record_settlement(group_id, paid_by, paid_to, amount, settled_on):
    amount = round(float(amount), 2)

    if paid_by == paid_to:
        raise ValueError("Payer and receiver cannot be the same member.")
    if amount <= 0:
        raise ValueError("Settlement amount must be greater than zero.")
    if not is_group_member(group_id, paid_by):
        raise ValueError("Payer must be a member of this group.")
    if not is_group_member(group_id, paid_to):
        raise ValueError("Receiver must be a member of this group.")

    settlement_id, _ = execute(
        """
        INSERT INTO settlements (group_id, paid_by, paid_to, amount, settled_on)
        VALUES (%s, %s, %s, %s, %s)
        """,
        (group_id, paid_by, paid_to, amount, settled_on)
    )
    return settlement_id


def get_group_settlements(group_id):
    query = """
        SELECT
            s.settlement_id,
            p.member_name AS paid_by_name,
            r.member_name AS paid_to_name,
            s.amount,
            s.settled_on
        FROM settlements s
        JOIN members p ON s.paid_by = p.member_id
        JOIN members r ON s.paid_to = r.member_id
        WHERE s.group_id = %s
        ORDER BY s.settled_on DESC, s.settlement_id DESC
    """
    return fetch_all(query, (group_id,))