from src.news import generate_news
from src.telegram_bot import send_telegram


def main():
    print("Starting daily AI news automation...")
    try:
        report = generate_news()
        print("Gemini research completed.")
        print("Sending report to Telegram...")
        send_telegram(report)
        print("Successfully delivered AI news!")
    except Exception as error:
        print(f"Automation failed: {error}")
        raise


if __name__ == "__main__":
    main()
