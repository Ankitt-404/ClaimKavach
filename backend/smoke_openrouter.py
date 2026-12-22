import os

from dotenv import load_dotenv

load_dotenv()

from app.llm.openrouter import send_to_openrouter

print(
    send_to_openrouter(
        os.environ["OPENROUTER_MODEL"],
        [{"role": "user", "content": "Reply with the single word OK"}],
        None,
        30,
    )
)