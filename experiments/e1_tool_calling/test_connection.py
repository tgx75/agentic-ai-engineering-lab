from common.llm_client import DeepSeekClient
from common.logging_config import setup_logging


def main():

    setup_logging()

    client = DeepSeekClient()

    print("Testing DeepSeek API connection...")

    answer = client.test_connection()

    print("\nAPI Response:")
    print(answer)

    print("\nConnection test completed.")


if __name__ == "__main__":
    main()
