"""Launched only by the Spring resource integration test with isolated fixtures."""

import os
import time
from threading import Thread

import httpx
import uvicorn

from acadence_rag import api, db, worker
from acadence_rag.answers import INSUFFICIENT, answer


def pdf():
    text = b"BT /F1 14 Tf 50 700 Td (Breadth first search uses a FIFO queue.) Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>"
        ),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(text), text),
    ]
    data = b"%PDF-1.4\n"
    offsets = []
    for index, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data += b"%d 0 obj\n%s\nendobj\n" % (index, obj)
    start = len(data)
    data += b"xref\n0 6\n0000000000 65535 f \n"
    for offset in offsets:
        data += b"%010d 00000 n \n" % offset
    return (
        data + b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % start
    )


def main():
    offering = int(os.environ["TEST_OFFERING"])
    staff = {"Authorization": "Bearer " + os.environ["TEST_STAFF_JWT"]}
    student = {"Authorization": "Bearer " + os.environ["TEST_STUDENT_JWT"]}
    base = f"/api/v1/offerings/{offering}"
    original_pending = worker.pending

    def scoped_pending():
        job = original_pending(offering_id=offering)
        return job

    worker.pending = scoped_pending
    api.answer = lambda ctx: answer(ctx, lambda _: "FIFO queue [S1]")
    config = uvicorn.Config(
        api.app, host="127.0.0.1", port=int(os.environ["TEST_RAG_PORT"])
    )
    server = uvicorn.Server(config)
    thread = Thread(target=server.run, daemon=True)
    thread.start()
    try:
        with httpx.Client(
            base_url="http://127.0.0.1:" + os.environ["TEST_SPRING_PORT"],
            timeout=180,
            trust_env=False,
        ) as client:
            upload = {
                "data": {"title": "BFS"},
                "files": {"file": ("bfs.pdf", pdf(), "application/pdf")},
            }
            assert (
                client.post(base + "/resources", headers=student, **upload).status_code
                == 403
            )
            result = client.post(
                base + "/resources", headers=staff, **upload
            ).raise_for_status()
            assert result.status_code == 202
            rid = result.json()["resourceId"]
            resource = f"/api/v1/resources/{rid}"
            assert client.get(resource, headers=student).status_code == 403
            for _ in range(240):
                status = (
                    client.get(resource, headers=staff)
                    .raise_for_status()
                    .json()["processingStatus"]
                )
                if status in ("READY", "FAILED"):
                    break
                time.sleep(1)
            assert status == "READY", status
            with db.connect() as conn:
                assert conn.execute(
                    "SELECT vector_dims(embedding) FROM public.document_chunks "
                    "WHERE resource_id=%s AND embedding IS NOT NULL",
                    (rid,),
                ).fetchone() == (384,)

            def ask():
                return (
                    client.post(
                        base + "/rag/answer",
                        headers=student,
                        json={"question": "Which queue does breadth first search use?"},
                    )
                    .raise_for_status()
                    .json()
                )

            assert ask()["answer"] == INSUFFICIENT
            uid = int(os.environ["TEST_STUDENT_ID"])
            client.post(
                resource + "/access", headers=staff, json={"userId": uid}
            ).raise_for_status()
            assert ask()["citations"]["S1"]["resource_id"] == rid
            client.delete(resource + f"/access/{uid}", headers=staff).raise_for_status()
            assert ask() == {"answer": INSUFFICIENT, "citations": {}}
    finally:
        server.should_exit = True
        thread.join(10)


if __name__ == "__main__":
    main()
