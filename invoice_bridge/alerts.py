"""Durable SMTP outbox worker. Configure an approved OCI Email Delivery sender."""
import argparse
import os
import smtplib
import ssl
import time
from email.message import EmailMessage
from .production_store import ProductionStore


def deliver_one(store, send):
    now = time.time()
    with store.connection(True) as db:
        row = db.execute("SELECT * FROM outbox WHERE delivered IS NULL AND next_attempt<=? ORDER BY created LIMIT 1",(now,)).fetchone()
        if not row: return False
        row = dict(row)
        # Lease the message before network I/O. Delivery is at least once.
        db.execute("UPDATE outbox SET attempts=attempts+1,next_attempt=? WHERE id=?",(now+120,row["id"]))
    try:
        send(row)
    except Exception:
        with store.connection(True) as db:
            db.execute("UPDATE outbox SET last_error=?,next_attempt=? WHERE id=?",
                       ("SMTP delivery failed",time.time()+min(3600,30*2**min(row["attempts"],7)),row["id"]))
    else:
        with store.connection(True) as db:
            db.execute("UPDATE outbox SET delivered=?,last_error=NULL WHERE id=?",(time.time(),row["id"]))
    return True


def smtp_send(row):
    msg = EmailMessage()
    msg["From"] = os.environ["ALERT_FROM"]
    msg["To"] = os.environ["ALERT_TO"]
    msg["Subject"] = "Invoice Bridge failure alert"
    msg["Message-ID"] = "<"+row["id"]+"@invoice-bridge>"
    msg.set_content(f"Event: {row['event']}\nReference: {row['reference']}\n")
    with smtplib.SMTP(os.environ["SMTP_HOST"],int(os.getenv("SMTP_PORT","587")),timeout=20) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        smtp.login(os.environ["SMTP_USER"],os.environ["SMTP_PASSWORD"])
        smtp.send_message(msg)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db",default=os.getenv("INVOICE_DB","/data/production.sqlite"))
    args = parser.parse_args()
    for key in ("SMTP_HOST","SMTP_USER","SMTP_PASSWORD","ALERT_FROM","ALERT_TO"):
        if not os.getenv(key): parser.error(key+" is required")
    store = ProductionStore(args.db)
    while True:
        if not deliver_one(store,smtp_send): time.sleep(5)


if __name__ == "__main__": main()
