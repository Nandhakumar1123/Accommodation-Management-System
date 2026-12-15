from app.database.session import SessionLocal, get_engine
from app.services.notifications import process_rent_reminders


def main() -> None:
    database = SessionLocal(bind=get_engine())
    try:
        result = process_rent_reminders(database)
    finally:
        database.close()
    print(
        "Rent reminder run complete: "
        f"{result['due_notifications_created']} due and "
        f"{result['overdue_notifications_created']} overdue notification(s) created."
    )


if __name__ == "__main__":
    main()
