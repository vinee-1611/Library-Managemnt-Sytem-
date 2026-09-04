from scheduled_jobs.jobs import send_due_reminders, calculate_overdues, update_ai_newsletter


def main():
    send_due_reminders()
    calculate_overdues()
    update_ai_newsletter()
    print('Scheduled jobs executed.')


if __name__ == '__main__':
    from app import app
    with app.app_context():
        main()