from criba_intake.jobs.notifications import SignedWebhook, sign_webhook, verify_webhook


def test_webhook_covers_timestamp_and_raw_body() -> None:
    signed = sign_webhook({"job_id": "job-042", "status": "failed"}, "secret", "1765890000")
    assert signed.signature.startswith("v1=")
    assert verify_webhook(signed, "secret")
    tampered = SignedWebhook(signed.body + b" ", signed.timestamp, signed.signature)
    assert not verify_webhook(tampered, "secret")
