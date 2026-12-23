WINDOW_SECONDS = 15 * 60
MAX_FAILURES_PER_EMAIL = 5
MAX_FAILURES_PER_IP = 20


def email_failure_key(email: str) -> str:
    return f"login_failures:email:{email[:254]}"


def ip_failure_key(client_ip: str) -> str:
    return f"login_failures:ip:{client_ip[:64]}"


def is_blocked(redis_client, email: str, client_ip: str) -> bool:
    email_failures = int(redis_client.get(email_failure_key(email)) or 0)
    ip_failures = int(redis_client.get(ip_failure_key(client_ip)) or 0)
    return email_failures >= MAX_FAILURES_PER_EMAIL or ip_failures >= MAX_FAILURES_PER_IP


def record_failure(redis_client, email: str, client_ip: str) -> None:
    for failure_key in (email_failure_key(email), ip_failure_key(client_ip)):
        failure_count = redis_client.incr(failure_key)
        if failure_count == 1:
            redis_client.expire(failure_key, WINDOW_SECONDS)


def clear_email_failures(redis_client, email: str) -> None:
    redis_client.delete(email_failure_key(email))