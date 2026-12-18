import mysql.connector
from db import fetch_all, fetch_one, execute


def add_member(name, phone):
    name = name.strip()
    phone = phone.strip()

    if name == "":
        raise ValueError("Member name cannot be empty.")
    if len(phone) != 10 or not phone.isdigit():
        raise ValueError("Phone number must be 10 digits.")

    try:
        member_id, _ = execute(
            "INSERT INTO members (member_name, phone) VALUES (%s, %s)",
            (name, phone)
        )
        return member_id
    except mysql.connector.IntegrityError:
        raise ValueError("This phone number is already registered.")


def create_group(group_name):
    group_name = group_name.strip()
    if group_name == "":
        raise ValueError("Group name cannot be empty.")

    group_id, _ = execute(
        "INSERT INTO expense_groups (group_name) VALUES (%s)",
        (group_name,)
    )
    return group_id


def add_member_to_group(group_id, member_id):
    already = fetch_one(
        "SELECT * FROM group_members WHERE group_id = %s AND member_id = %s",
        (group_id, member_id)
    )
    if already:
        raise ValueError("Member is already in this group.")

    execute(
        "INSERT INTO group_members (group_id, member_id) VALUES (%s, %s)",
        (group_id, member_id)
    )


def get_group_members(group_id):
    query = """
        SELECT m.member_id, m.member_name, m.phone
        FROM group_members gm
        JOIN members m ON gm.member_id = m.member_id
        WHERE gm.group_id = %s
    """
    return fetch_all(query, (group_id,))


def get_all_groups():
    return fetch_all("SELECT group_id, group_name FROM expense_groups")